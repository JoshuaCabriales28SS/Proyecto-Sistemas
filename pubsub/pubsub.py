import redis
import os
import threading
import json

# Configuración para conectar con Redis (host y puerto)
REDIS_HOST = os.getenv('REDIS_HOST', 'localhost')
REDIS_PORT = 6379

# Creo el cliente Redis, configurado para decodificar respuestas en texto
redis_client = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)

# Nombre del canal Redis donde se publican los mensajes de fragmentos
PUBSUB_CHANNEL = 'fragmentos_canal'

def publicar_fragmento(fragmento, nodo_id):
    mensaje = json.dumps({
        "fragmento": fragmento,
        "nodo_id": nodo_id
    })
    redis_client.publish(PUBSUB_CHANNEL, mensaje)
    print(f"[PUBSUB] Publicado_ Nodo {nodo_id} - Fragmento: {fragmento}")

def suscripcion_fragmento(callback):
    pubsub = redis_client.pubsub()
    pubsub.subscribe(PUBSUB_CHANNEL)

    def escuchar():
        print(f"[PUBSUB] Suscrito al canal {PUBSUB_CHANNEL}")
        for mensaje in pubsub.listen():
            # Solo manejo los mensajes del tipo 'message', que contienen datos
            if mensaje['type'] == "message":
                data = json.loads(mensaje["data"])
                fragmento = data.get("fragmento")
                nodo_id = data.get("nodo_id")
                # Llamo a la función callback con fragmento y nodo_id
                callback(fragmento, nodo_id)

    # Corregido: PASO la función escuchar como target, no la ejecuto inmediatamente
    thread = threading.Thread(target=escuchar, daemon=True)
    thread.start()
