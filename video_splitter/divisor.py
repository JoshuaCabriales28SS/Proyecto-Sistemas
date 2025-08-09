import os
import requests  # Para hacer peticiones HTTP al API
from moviepy.editor import VideoFileClip

NODO_FRAGMENTOS = {
    "nodo1" : range(0, 4),
    "nodo2" : range(4, 7),
    "nodo3" : range(7, 10)
}

# Función para dividir el video en 10 partes y guardar los fragmentos en dos carpetas
def divisor_video(input_file, base_output_dir, num_partes=10):
    # Verifico que el archivo de video exista
    if not os.path.isfile(input_file):
        print(f"[ERROR] No se encontró el video o no existe: {input_file}")
        return
    
    try:
        # Abro el video con moviepy para manipularlo
        clip = VideoFileClip(input_file)
    except Exception as e:
        print(f"[ERROR] No se abrió el video: {e}")
        return
    
    # Duración total del video en segundos
    duracion = clip.duration
    
    # Duración aproximada de cada fragmento
    parte_duracion = duracion / num_partes
    
    # Lista para guardar las rutas de los fragmentos generados
    generados = []
    
    # URL donde está corriendo mi API para registrar fragmentos
    api_url = "http://localhost:8100"
    
    # Para cada fragmento que quiero crear
    for i in range(num_partes):
        start = i * parte_duracion      # Tiempo de inicio del fragmento
        end = (i + 1) * parte_duracion  # Tiempo final del fragmento
        
        # Nombre del archivo fragmento
        parte_file = f"parte_{i}.mp4"
        
        nodo_destino = None
        for nodo, indices in NODO_FRAGMENTOS.items():
            if i in indices:
                nodo_destino = nodo
                break
            
        if not nodo_destino:
            print(f"[ERROR] Fragmento {i} no asignado a ningun nodo")
            continue
        
        output_dir = os.path.join(base_output_dir, nodo_destino, "fragmentos")
        os.makedirs(output_dir, exist_ok = True)
        output_path = os.path.join(output_dir, parte_file)
        
        try:
            # Corto el video entre start y end y lo guardo
            parte = clip.subclip(start, end)
            parte.write_videofile(output_path, codec='libx264', logger=None)
            generados.append(output_path)

            # Ahora registro el fragmento en el API para que quede guardado en registry.json
            response = requests.post(f"{api_url}/registrar", json={
                "nodo_id": nodo_destino,
                "fragmento": parte_file
            })
            if response.status_code == 200:
                print(f"[INFO] Fragmento {parte_file} registrado correctamente por {nodo_destino}")
            else:
                print(f"[ERROR] No se pudo registrar fragmento {parte_file}: {response.text}")

        except Exception as e:
            print(f"[ERROR] Falló el fragmento {i}: {e}")
    
    # Cierro el clip para liberar recursos
    clip.close()
    
    # Imprimo la lista de fragmentos generados para tener registro
    print("División completa, fragmentos generados:")
    for path in generados:
        print(f" - {path}")

if __name__ == "__main__":
    # Rutas absolutas para no tener problemas con los directorios
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    
    # Ruta donde está el video original
    input_path = os.path.join(base_dir, "video", "video.mp4")
    nodos_base_dir = os.path.join(base_dir, "nodo")
    
    # Llamo a la función para dividir y registrar fragmentos
    divisor_video(input_path, nodos_base_dir)
