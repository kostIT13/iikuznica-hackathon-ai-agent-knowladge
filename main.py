import uvicorn


def main() -> None:
    uvicorn.run("ai_kuznica.bootstrap:app")


if __name__ == "__main__":
    main()
