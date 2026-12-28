"""Development: python run.py    Production: gunicorn run:app"""
import os

from dotenv import load_dotenv

load_dotenv()

from app import create_app  # noqa: E402

app = create_app()

if __name__ == "__main__":
    # Port 5000 is used by AirPlay on macOS, so the default is 5050.
    app.run(
        host="127.0.0.1",
        port=int(os.environ.get("PORT", 5050)),
        debug=app.config["APP_ENV"] == "development",
    )
