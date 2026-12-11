from app import models  # noqa: F401  -- imported so the tables register on Base
from app.database import Base, engine


def main() -> None:
    Base.metadata.create_all(engine)
    print("Tables ready: " + ", ".join(sorted(Base.metadata.tables)))


if __name__ == "__main__":
    main()
