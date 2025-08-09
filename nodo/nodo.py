import os
import socket
import threading
import logging
import json
import requests
import time
import shutil
from fastapi import FastAPI
from fastapi.responses import FileResponse
import uvicorn

# Importa funciones para publicar y suscribirse a eventos de Redis Pub/Sub
import sys
sys.path.append('/app')
from pubsub.pubsub import publicar_fragmento, suscripcion_fragmento

# La configuracion de logging para los avisos
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler('nodo.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Obtengo el ID de este nodo y la URL de la API central desde variables de entorno
nodo_id = os.getenv("NODE_ID", "nodo1")
api_url = os.getenv("API_URL", "http://localhost:8100")
redis_host = os.getenv("REDIS_HOST", "localhost")
peer_port = int(os.getenv("PEER_PORT", "9101"))
api_port = peer_port + 1000

# Modificado para usar nombres de servicio Docker
PEER_HOSTS = {
    "nodo1": "nodo1",
    "nodo2": "nodo2",
    "nodo3": "nodo3"
}

PEER_PORTS = {
    "nodo1": 9101,
    "nodo2": 9102,
    "nodo3": 9103
}

# Carpetas de cada nodo
CARPETA_LOCAL = "fragmentos"
CARPETA_RECIBIDO = "recibido"
os.makedirs(CARPETA_LOCAL, exist_ok=True)
os.makedirs(CARPETA_RECIBIDO, exist_ok=True)

class Nodo:
    def __init__(self, nodo_id, api_url):
        self.nodo_id = nodo_id
        self.api_url = api_url
        self.fragmentos = set()
        self.cargar_fragmentos_existentes()

        if self.nodo_id != "nodo1":
            suscripcion_fragmento(self.recibir_fragmento)

    def cargar_fragmentos_existentes(self):
        # Buscar fragmentos tanto en local como en recibido
        for carpeta in [CARPETA_LOCAL, CARPETA_RECIBIDO]:
            archivos = os.listdir(carpeta)
            for archivo in archivos:
                if archivo.endswith(".mp4"):
                    self.registrar_fragmento(archivo)

    def registrar_fragmento(self, fragmento):
        if fragmento not in self.fragmentos:
            self.fragmentos.add(fragmento)
            try:
                res = requests.post(f"{self.api_url}/registrar", json={
                    "nodo_id": self.nodo_id,
                    "fragmento": fragmento
                }, timeout=5)
                if res.status_code == 200:
                    logger.info(f"Fragmento {fragmento} registrado en API")
                    publicar_fragmento(fragmento, self.nodo_id)
                else:
                    logger.warning(f"Error registrando en API: {res.text}")
            except Exception as e:
                logger.error(f"Error conectando a API: {e}")

    def recibir_fragmento(self, fragmento, nodo_emisor):
        if nodo_emisor != self.nodo_id and fragmento not in self.fragmentos:
            logger.info(f"Anunciado fragmento {fragmento} desde {nodo_emisor}")
            puerto_destino = PEER_PORTS.get(nodo_emisor)
            if puerto_destino is not None:
                self.pedir_fragmento_con_reintentos(fragmento, nodo_emisor, puerto_destino)
            else:
                logger.warning(f"Peer desconocido: {nodo_emisor}")

    def esperar_fragmento(self, host, puerto, timeout=30):
        inicio = time.time()
        while time.time() - inicio < timeout:
            try:
                if host is None:
                    raise ValueError("El host no puede ser None")
                
                with socket.create_connection((host, puerto), timeout=5):
                    return True
            except (ConnectionRefusedError, socket.timeout, socket.gaierror) as e:
                logger.debug(f"Esperando conexión: {str(e)}")
                time.sleep(1)
            except Exception as e:
                logger.error(f"Error inesperado: {str(e)}")
                return False
        return False

    def pedir_fragmento_con_reintentos(self, fragmento, nodo_destino, puerto_destino, reintentos=5, espera=10):
        host_destino = PEER_HOSTS.get(nodo_destino)
        if not host_destino:
            logger.warning(f"Peer {nodo_destino} no tiene hostname conocido")
            return

        for intento in range(1, reintentos+1):
            try:
                logger.info(f"Intento {intento} para obtener {fragmento} de {nodo_destino}")
                if self.esperar_fragmento(host_destino, puerto_destino):
                    if self.pedir_fragmento_socket(fragmento, host_destino, puerto_destino):
                        return  # Salir si se completa con éxito
            except Exception as e:
                logger.warning(f"Intento {intento} fallido: {str(e)}")
                if intento < reintentos:  # No esperar después del último intento
                    time.sleep(espera)
        
        logger.error(f"No se pudo obtener {fragmento} de {nodo_destino} después de {reintentos} intentos")

    def pedir_fragmento_socket(self, fragmento, host_destino, puerto_destino):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(10)
                s.connect((host_destino, puerto_destino))
                s.sendall(fragmento.encode())
                
                data = s.recv(1024)
                if data == b"NOPE":
                    logger.warning(f"Nodo {host_destino} no tiene {fragmento}")
                    return False
                
                # Guardar solo en recibido
                filepath = os.path.join(CARPETA_RECIBIDO, fragmento)
                with open(filepath, "wb") as f:
                    while True:
                        chunk = s.recv(1024)
                        if not chunk:
                            break
                        f.write(chunk)
                
                # Registrar el fragmento sin moverlo a fragmentos
                self.registrar_fragmento(fragmento)
                logger.info(f"Fragmento {fragmento} recibido correctamente de {host_destino} (guardado en recibido)")
                return True
        except socket.timeout:
            logger.warning(f"Timeout al recibir {fragmento} de {host_destino}")
            return False
        except Exception as e:
            logger.error(f"Error al recibir {fragmento}: {str(e)}")
            return False

def socket_server():
    def handle_client(conn, addr):
        try:
            fragmento = conn.recv(1024).decode().strip()
            # Buscar en ambas carpetas
            for carpeta in [CARPETA_LOCAL, CARPETA_RECIBIDO]:
                file_path = os.path.join(carpeta, fragmento)
                if os.path.exists(file_path):
                    with open(file_path, "rb") as f:
                        while chunk := f.read(1024):
                            conn.sendall(chunk)
                    return
            conn.sendall(b"NOPE")
        except Exception as e:
            logger.error(f"Error en servidor socket: {e}")
        finally:
            conn.close()

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        server.bind(("0.0.0.0", peer_port))
        server.listen()
        logger.info(f"Servidor socket escuchando en puerto {peer_port}")
        while True:
            conn, addr = server.accept()
            threading.Thread(target=handle_client, args=(conn, addr), daemon=True).start()
    except Exception as e:
        logger.error(f"Error al iniciar el servidor socket: {e}")
    finally:
        server.close()

app = FastAPI()

@app.get("/download/{fragmento}")
def descargar_fragmento(fragmento: str):
    # Buscar en ambas carpetas
    for carpeta in [CARPETA_LOCAL, CARPETA_RECIBIDO]:
        file_path = os.path.join(carpeta, fragmento)
        if os.path.exists(file_path):
            return FileResponse(path=file_path, media_type="video/mp4", filename=fragmento)
    return {"error": "Fragmento no encontrado"}

@app.post("/pedir/{fragmento}/{peer}")
def solicitar_fragmento(fragmento: str, peer: str):
    puerto_destino = PEER_PORTS.get(peer)
    if puerto_destino is None:
        return {"error": "Peer desconocido"}
    nodo.pedir_fragmento_con_reintentos(fragmento, peer, puerto_destino)
    return {"mensaje": f"Solicitud enviada a {peer}"}

nodo = Nodo(nodo_id=nodo_id, api_url=api_url)

def interfaz_consola():
    print(f"Interfaz de consola para {nodo_id}")
    print(f"Comandos disponibles:")
    print(f"    pedir <fragmento> <peer_id>     - Solicitar un fragmento a otro nodo")
    print(f"    listar                         - Lista todos los fragmentos disponibles")
    print(f"    salir                          - Termina la interfaz")
    while True:
        cmd = input("> ").strip()
        if cmd == "salir":
            break
        elif cmd.startswith("pedir "):
            partes = cmd.split()
            if len(partes) == 3:
                fragmento, peer = partes[1], partes[2]
                puerto_destino = PEER_PORTS.get(peer)
                if puerto_destino is None:
                    print("Peer desconocido")
                else:
                    nodo.pedir_fragmento_con_reintentos(fragmento, peer, puerto_destino)
            else:
                print("Uso correcto: pedir <fragmento> <peer_id>")
        elif cmd == "listar":
            print("Fragmentos disponibles:")
            print("Locales:")
            for f in os.listdir(CARPETA_LOCAL):
                if f.endswith(".mp4"):
                    print(f"- {f}")
            print("\nRecibidos:")
            for f in os.listdir(CARPETA_RECIBIDO):
                if f.endswith(".mp4"):
                    print(f"- {f}")
        else:
            print("Comando no reconocido, prueba otra vez")

if __name__ == "__main__":
    nodo = Nodo(nodo_id=nodo_id, api_url=api_url)
    threading.Thread(target=socket_server, daemon=True).start()
    threading.Thread(target=lambda: uvicorn.run(app, host="0.0.0.0", port=api_port), daemon=True).start()
    #interfaz de la consola 
    interfaz_consola()
    # Pasos para ejecutar el proyecto
    #Primero colocarse en la carpeta nodo para descargar los requerimientos 
    #pip install -r requirements.txt
    #salir de la carpeta nodo y ejecutar el archivo divisor.py

# python video_splitter/divisor.py
# docker-compose up --build

# Para interactuar con la consola, en otra terminal, escribir este comando para poder pedir fragmentos, se necesita activar los nodos con los que se hara el intercambio

# Comando para iniciar los nodos para hacer peticiones de fragmentos
#docker-compose up --build o docker-compose build
#una vez hecha la peticion hacer lo siguiente para los nodos
# docker-compose run --service-ports --rm -it nodo1

# docker-compose run --service-ports --rm -it nodo2

# docker-compose run --service-ports --rm -it nodo3
