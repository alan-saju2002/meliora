import os
import sys
import asyncio
import logging
from pathlib import Path
from aiohttp import web

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from .config import (
    STATIC_DIR, TEMPLATES_DIR, UPLOADS_DIR, APP_HOST, APP_PORT,
    FESTIVAL_NAME, FESTIVAL_SUBTITLE
)
from .database import init_db
from .routes.student_routes import student_routes
from .routes.admin_routes import admin_routes
from .routes.master_routes import master_routes
from .routes.public_routes import public_routes
from .routes.volunteer_routes import volunteer_routes

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("meliora.app")

async def render_template(path: Path) -> web.Response:
    """Helper to serve HTML files with UTF-8 encoding."""
    if not path.exists():
        return web.Response(text=f"Template {path.name} not found.", status=404)
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    return web.Response(text=content, content_type="text/html", charset="utf-8")

# Page View Handlers
async def index_view(request: web.Request):
    return await render_template(TEMPLATES_DIR / "index.html")

async def register_view(request: web.Request):
    return await render_template(TEMPLATES_DIR / "student_register.html")

async def student_portal_view(request: web.Request):
    return await render_template(TEMPLATES_DIR / "student_portal.html")

async def admin_portal_view(request: web.Request):
    return await render_template(TEMPLATES_DIR / "admin_portal.html")

async def master_portal_view(request: web.Request):
    return await render_template(TEMPLATES_DIR / "master_portal.html")

async def volunteer_portal_view(request: web.Request):
    return await render_template(TEMPLATES_DIR / "volunteer_portal.html")

@web.middleware
async def error_middleware(request: web.Request, handler):
    try:
        response = await handler(request)
        return response
    except web.HTTPException as ex:
        # If request is API call, return JSON response
        if request.path.startswith("/api/"):
            return web.json_response({"error": ex.reason or ex.text}, status=ex.status)
        raise
    except Exception as e:
        logger.error(f"Unhandled exception on {request.path}: {e}", exc_info=True)
        if request.path.startswith("/api/"):
            return web.json_response({"error": f"Internal server error: {str(e)}"}, status=500)
        return web.Response(text=f"An error occurred: {str(e)}", status=500)

def create_app() -> web.Application:
    """Creates and configures the aiohttp application."""
    init_db()
    app = web.Application(middlewares=[error_middleware], client_max_size=10 * 1024 * 1024)

    # Attach API Route Tables
    app.add_routes(student_routes)
    app.add_routes(admin_routes)
    app.add_routes(master_routes)
    app.add_routes(public_routes)
    app.add_routes(volunteer_routes)

    # Page Routes
    app.router.add_get("/", index_view)
    app.router.add_get("/register", register_view)
    app.router.add_get("/student", student_portal_view)
    app.router.add_get("/admin", admin_portal_view)
    app.router.add_get("/college", admin_portal_view)
    app.router.add_get("/master", master_portal_view)
    app.router.add_get("/volunteer", volunteer_portal_view)

    # Static Assets & Uploads
    app.router.add_static("/static/", path=STATIC_DIR, name="static")
    app.router.add_static("/uploads/", path=UPLOADS_DIR, name="uploads")

    return app

def main():
    app = create_app()
    logger.info(f"Starting {FESTIVAL_NAME} ({FESTIVAL_SUBTITLE}) on http://{APP_HOST}:{APP_PORT}")
    web.run_app(app, host=APP_HOST, port=APP_PORT)

if __name__ == "__main__":
    main()
