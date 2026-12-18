---
description: Verifica que todo compila y que el backend responde antes de dar algo por terminado
---
Ejecuta y reporta en una tabla corta (componente → OK/fallo):
1. `python -m py_compile agente/agente.py agente/captura.py nucleo/config.py nucleo/procesar.py nucleo/ia.py backend/api.py`
2. `cd frontend && npm run build`
3. Si Docker está disponible: `docker compose up -d --build` y una petición GET a `http://localhost:8080/api/salud`.
4. Si cambiaste `agente/captura.py`, recuerda al usuario correr `probar_audio.bat`, porque no se puede probar audio real desde aquí.
