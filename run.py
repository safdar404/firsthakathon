"""NaqshaCheck AI: the main file to run.

    python run.py          (or press F5 in VS Code: "Run NaqshaCheck")

Starts the API and, if the frontend has been built (cd frontend && npm install && npm run build),
the full web app at http://localhost:8000. API docs: http://localhost:8000/docs
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)

try:
    import uvicorn
    from dotenv import load_dotenv
except ModuleNotFoundError:
    sys.exit("Packages are missing. Run:  python -m pip install -r requirements.txt  (inside your .venv)")

load_dotenv(ROOT / ".env", override=False)


def main() -> None:
    from app.agents import llm  # noqa: E402  (after .env is loaded)

    port = int(os.getenv("PORT") or 8000)
    ui = (ROOT / "frontend" / "dist" / "index.html").exists()
    prov = llm.provider()
    print("\n  NaqshaCheck AI")
    print(f"  Web app : http://localhost:{port}" + ("" if ui else "   (UI not built yet: cd frontend && npm install && npm run build)"))
    print(f"  API docs: http://localhost:{port}/docs")
    print(f"  LLM     : {prov} ({llm.model_name()})" + ("   (no key: using built-in templates)" if prov == "none" else ""))
    print("  Stop    : Ctrl+C\n")
    uvicorn.run("app.main:app", host="127.0.0.1", port=port, reload=True, reload_dirs=[str(BACKEND / "app")])


if __name__ == "__main__":
    main()
