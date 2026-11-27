import uvicorn


def main() -> None:
    uvicorn.run("ai_kuznica.bootstrap:app", access_log=False)


if __name__ == "__main__":
    main()
