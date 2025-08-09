from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import json
import os

# Definir la API principal
app = FastAPI()

@app.get("/")
def read_root():
    return {"message": "API funcionando correctamente"}

# Ruta al archivo de registro
registry_folder = "/app/registry_data"
registry_file = os.path.join(registry_folder, "registry.json")

# Asegúrate de que la carpeta existe
os.makedirs(registry_folder, exist_ok=True)

# Cargar el archivo de registro si existe, o crear uno vacío
if os.path.exists(registry_file):
    with open(registry_file, "r") as f:
        try:
            # Carga el contenido del archivo
            registry = json.load(f)
        except json.JSONDecodeError:
            # Si el archivo no cargo, lo reinicia
            print("[API] registry.json está corrupto o vacío. Reiniciando.")
            registry = {}
else:
    # Si no existe, lo inicializa vacio
    registry = {}

# Modelo para el registro
class RegistroFragmento(BaseModel):
    # La estructura del registro para cada fragmento
    nodo_id: str
    fragmento: str

# Endpoint para registrar fragmento
@app.post("/registrar")
def registrar_fragmento(data: RegistroFragmento):
    print(f"[API] Intento de registro: nodo={data.nodo_id}, fragmento={data.fragmento}")

    registry.setdefault(data.fragmento, [])

    if data.nodo_id not in registry[data.fragmento]:
        # Se agrega el nodo al registrro del fragmento
        print(f"[API] Registrando nuevo nodo para fragmento {data.fragmento}")
        registry[data.fragmento].append(data.nodo_id)
        try:
            with open(registry_file, "w") as f:
                json.dump(registry, f, indent=4)
            print(f"[API] Registro guardado en {registry_file}")
        except Exception as e:
            print(f"[API] Error al guardar el registro: {e}")
            raise HTTPException(status_code=500, detail="Error al guardar el registro")

    return {"mensaje": "Fragmento registrado correctamente"}

# Endpoint para obtener nodos que tienen un fragmento
@app.get("/fragmento/{fragmento}")
def get_nodos_fragmento(fragmento: str):
    if fragmento in registry:
        return {"nodos": registry[fragmento]}
    else:
        raise HTTPException(status_code=404, detail="Fragmento no encontrado")
