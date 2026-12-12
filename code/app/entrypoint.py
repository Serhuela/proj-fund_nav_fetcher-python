"""Punto de entrada del contenedor para el arranque compartido de la aplicación."""

from app.application import run


def main() -> None:
    run()


if __name__ == "__main__":
    main()
