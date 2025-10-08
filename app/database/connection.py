"""Database connection and session management."""
import logging
from sqlmodel import SQLModel, create_engine, Session
from config import Config

logger = logging.getLogger(__name__)

# Create database engine
engine = create_engine(
    Config.DATABASE_URL,
    echo=False,  # Set to True for SQL query logging
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=10
)


def init_db():
    """Initialize database tables."""
    try:
        SQLModel.metadata.create_all(engine)
        logger.info("[Database] Tables created successfully")
    except Exception as e:
        logger.error(f"[Database] Error creating tables: {e}")
        raise


def get_session():
    """Get a database session."""
    with Session(engine) as session:
        yield session
