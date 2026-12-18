"""Ponto de entrada do gunicorn e do servidor local (python wsgi.py)."""
from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(debug=True, port=5000)
