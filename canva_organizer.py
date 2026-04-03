#!/usr/bin/env python3
"""
Agente organizador de dashboards de Cowork en Canva
Usa Claude Opus 4.6 con tool use para analizar y organizar diseños automáticamente.

Uso:
    python canva_organizer.py

Variables de entorno requeridas:
    ANTHROPIC_API_KEY   - Clave de la API de Anthropic
    CANVA_ACCESS_TOKEN  - Token de acceso de la API de Canva
"""

import json
import os
import sys
from typing import Any

import httpx
from anthropic import Anthropic
from dotenv import load_dotenv

load_dotenv()

ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY")
CANVA_ACCESS_TOKEN = os.environ.get("CANVA_ACCESS_TOKEN")
CANVA_API_BASE = "https://api.canva.com/rest/v1"

if not ANTHROPIC_API_KEY:
    sys.exit("Error: falta la variable ANTHROPIC_API_KEY")
if not CANVA_ACCESS_TOKEN:
    sys.exit("Error: falta la variable CANVA_ACCESS_TOKEN")

client = Anthropic()
canva_headers = {
    "Authorization": f"Bearer {CANVA_ACCESS_TOKEN}",
    "Content-Type": "application/json",
}

# ---------------------------------------------------------------------------
# Implementaciones de herramientas Canva
# ---------------------------------------------------------------------------

def _canva_get(path: str, params: dict | None = None) -> dict:
    url = f"{CANVA_API_BASE}{path}"
    with httpx.Client(timeout=30) as http:
        resp = http.get(url, headers=canva_headers, params=params or {})
        resp.raise_for_status()
        return resp.json()


def _canva_post(path: str, body: dict) -> dict:
    url = f"{CANVA_API_BASE}{path}"
    with httpx.Client(timeout=30) as http:
        resp = http.post(url, headers=canva_headers, json=body)
        resp.raise_for_status()
        return resp.json()


def tool_list_designs(query: str = "", limit: int = 50) -> str:
    """Lista diseños en Canva, opcionalmente filtrando por texto."""
    params: dict[str, Any] = {"ownership": "any", "limit": min(limit, 50)}
    if query:
        params["query"] = query
    try:
        data = _canva_get("/designs", params)
        items = data.get("items", [])
        designs = []
        for item in items:
            d = item.get("design", item)
            designs.append({
                "id": d.get("id"),
                "title": d.get("title") or "(sin título)",
                "created_at": d.get("created_at"),
                "updated_at": d.get("updated_at"),
                "page_count": d.get("page_count"),
                "view_url": d.get("urls", {}).get("view_url"),
            })
        return json.dumps({"designs": designs, "total": len(designs)}, ensure_ascii=False)
    except httpx.HTTPStatusError as e:
        return json.dumps({"error": str(e), "status_code": e.response.status_code})


def tool_list_folders(parent_folder_id: str = "root") -> str:
    """Lista carpetas (y diseños) dentro de una carpeta de Canva."""
    try:
        data = _canva_get(f"/folders/{parent_folder_id}/items", {"item_types": "folder"})
        items = data.get("items", [])
        folders = []
        for item in items:
            f = item.get("folder", {})
            folders.append({
                "id": f.get("id"),
                "name": f.get("name"),
                "created_at": f.get("created_at"),
            })
        return json.dumps({"folders": folders, "total": len(folders)}, ensure_ascii=False)
    except httpx.HTTPStatusError as e:
        return json.dumps({"error": str(e), "status_code": e.response.status_code})


def tool_create_folder(name: str, parent_folder_id: str = "root") -> str:
    """Crea una nueva carpeta en Canva."""
    try:
        data = _canva_post("/folders", {"name": name, "parent_folder_id": parent_folder_id})
        folder = data.get("folder", data)
        return json.dumps({
            "success": True,
            "folder_id": folder.get("id"),
            "name": folder.get("name"),
        }, ensure_ascii=False)
    except httpx.HTTPStatusError as e:
        return json.dumps({"error": str(e), "status_code": e.response.status_code})


def tool_move_to_folder(item_id: str, folder_id: str) -> str:
    """Mueve un diseño o carpeta a otra carpeta de Canva."""
    try:
        _canva_post(f"/folders/{folder_id}/items/move", {"item_id": item_id})
        return json.dumps({"success": True, "item_id": item_id, "moved_to": folder_id})
    except httpx.HTTPStatusError as e:
        return json.dumps({"error": str(e), "status_code": e.response.status_code})


def tool_get_design_details(design_id: str) -> str:
    """Obtiene información detallada de un diseño específico."""
    try:
        data = _canva_get(f"/designs/{design_id}")
        d = data.get("design", data)
        return json.dumps({
            "id": d.get("id"),
            "title": d.get("title") or "(sin título)",
            "created_at": d.get("created_at"),
            "updated_at": d.get("updated_at"),
            "page_count": d.get("page_count"),
            "owner": d.get("owner", {}),
            "urls": d.get("urls", {}),
        }, ensure_ascii=False)
    except httpx.HTTPStatusError as e:
        return json.dumps({"error": str(e), "status_code": e.response.status_code})


# ---------------------------------------------------------------------------
# Definición de herramientas para Claude
# ---------------------------------------------------------------------------

TOOLS = [
    {
        "name": "list_designs",
        "description": (
            "Lista todos los diseños de Canva del usuario. "
            "Puedes filtrar con un texto de búsqueda opcional."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Texto de búsqueda opcional para filtrar diseños por título.",
                },
                "limit": {
                    "type": "integer",
                    "description": "Número máximo de resultados (máx. 50).",
                    "default": 50,
                },
            },
        },
    },
    {
        "name": "list_folders",
        "description": "Lista las carpetas dentro de una carpeta de Canva.",
        "input_schema": {
            "type": "object",
            "properties": {
                "parent_folder_id": {
                    "type": "string",
                    "description": "ID de la carpeta padre. Usa 'root' para el nivel raíz.",
                    "default": "root",
                },
            },
        },
    },
    {
        "name": "create_folder",
        "description": "Crea una nueva carpeta en Canva para organizar diseños.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Nombre de la nueva carpeta.",
                },
                "parent_folder_id": {
                    "type": "string",
                    "description": "ID de la carpeta padre. Usa 'root' para el nivel raíz.",
                    "default": "root",
                },
            },
            "required": ["name"],
        },
    },
    {
        "name": "move_to_folder",
        "description": "Mueve un diseño o carpeta a una carpeta destino en Canva.",
        "input_schema": {
            "type": "object",
            "properties": {
                "item_id": {
                    "type": "string",
                    "description": "ID del diseño o carpeta a mover.",
                },
                "folder_id": {
                    "type": "string",
                    "description": "ID de la carpeta destino.",
                },
            },
            "required": ["item_id", "folder_id"],
        },
    },
    {
        "name": "get_design_details",
        "description": "Obtiene información detallada de un diseño específico de Canva.",
        "input_schema": {
            "type": "object",
            "properties": {
                "design_id": {
                    "type": "string",
                    "description": "ID del diseño a consultar.",
                },
            },
            "required": ["design_id"],
        },
    },
]

TOOL_HANDLERS = {
    "list_designs": lambda inp: tool_list_designs(
        inp.get("query", ""), inp.get("limit", 50)
    ),
    "list_folders": lambda inp: tool_list_folders(inp.get("parent_folder_id", "root")),
    "create_folder": lambda inp: tool_create_folder(
        inp["name"], inp.get("parent_folder_id", "root")
    ),
    "move_to_folder": lambda inp: tool_move_to_folder(inp["item_id"], inp["folder_id"]),
    "get_design_details": lambda inp: tool_get_design_details(inp["design_id"]),
}

# ---------------------------------------------------------------------------
# Bucle agentico
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """\
Eres un agente especializado en organizar dashboards de un espacio de coworking en Canva.

Tu objetivo es:
1. Listar todos los diseños existentes en Canva.
2. Analizar sus títulos y fechas para identificar cuáles son dashboards de coworking.
3. Crear una estructura de carpetas lógica. Categorías sugeridas:
   - "Coworking - Dashboards"   → dashboards de clientes, abonos, métricas
   - "Coworking - Marketing"    → materiales promocionales, redes sociales
   - "Personal"                 → currículums, tarjetas personales
   - "Plantillas y Otros"       → todo lo demás
4. Mover cada diseño a la carpeta correspondiente.
5. Al finalizar, mostrar un resumen detallado de lo que organizaste:
   - Cuántos diseños hay en total.
   - Cuántos se movieron y a qué carpeta.
   - Cuántos se dejaron sin mover (y por qué).

Usa las herramientas disponibles para completar la tarea de forma autónoma.
Si un diseño no tiene título, usa la fecha de creación y el número de páginas para inferir su categoría.
Sé prudente: si no estás seguro de la categoría de un diseño, ponlo en "Plantillas y Otros".
"""


def run_agent() -> None:
    messages: list[dict] = [
        {
            "role": "user",
            "content": (
                "Por favor organiza todos mis dashboards de coworking en Canva. "
                "Lista los diseños, crea las carpetas necesarias, mueve cada diseño "
                "a la carpeta correcta y dame un resumen final."
            ),
        }
    ]

    print("🤖 Agente Canva iniciado...\n")

    while True:
        response = client.messages.create(
            model="claude-opus-4-6",
            max_tokens=4096,
            thinking={"type": "adaptive"},
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
        )

        # Mostrar bloques de texto del agente
        for block in response.content:
            if block.type == "thinking":
                print(f"[pensando] {block.thinking[:200]}...\n" if len(block.thinking) > 200 else f"[pensando] {block.thinking}\n")
            elif block.type == "text":
                print(block.text)

        # Agregar la respuesta del asistente al historial
        messages.append({"role": "assistant", "content": response.content})

        # Si no hay más llamadas a herramientas, terminamos
        if response.stop_reason == "end_turn":
            break

        # Ejecutar las herramientas solicitadas
        tool_results = []
        for block in response.content:
            if block.type == "tool_use":
                tool_name = block.name
                tool_input = block.input
                print(f"\n🔧 Ejecutando: {tool_name}({json.dumps(tool_input, ensure_ascii=False)})")

                handler = TOOL_HANDLERS.get(tool_name)
                if handler:
                    result = handler(tool_input)
                else:
                    result = json.dumps({"error": f"Herramienta '{tool_name}' no encontrada."})

                print(f"   ↳ {result[:200]}{'...' if len(result) > 200 else ''}")
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": result,
                })

        if tool_results:
            messages.append({"role": "user", "content": tool_results})


if __name__ == "__main__":
    run_agent()
