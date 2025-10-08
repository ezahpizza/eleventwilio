"""Database migration and setup script."""
import logging
from sqlmodel import SQLModel, Session, select

from config import Config
from database.connection import engine
from models.lead_models import Lead

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def create_tables():
    """Create all database tables."""
    try:
        logger.info("Creating database tables...")
        SQLModel.metadata.create_all(engine)
        logger.info("✅ Tables created successfully!")
        return True
    except Exception as e:
        logger.error(f"❌ Error creating tables: {e}")
        return False


def verify_tables():
    """Verify tables exist and can be queried."""
    try:
        logger.info("Verifying database connection...")
        with Session(engine) as session:
            # Try to query the leads table
            statement = select(Lead).limit(1)
            result = session.exec(statement).first()
            logger.info("✅ Database connection verified!")
            
            # Count existing leads
            count_statement = select(Lead)
            all_leads = session.exec(count_statement).all()
            logger.info(f"📊 Current leads in database: {len(all_leads)}")
            return True
    except Exception as e:
        logger.error(f"❌ Error verifying tables: {e}")
        return False


def show_database_info():
    """Show database configuration info."""
    logger.info("=" * 60)
    logger.info("Database Configuration")
    logger.info("=" * 60)
    
    # Mask password in URL for display
    db_url = Config.DATABASE_URL
    if "@" in db_url:
        parts = db_url.split("@")
        credentials = parts[0].split("://")[1]
        if ":" in credentials:
            user = credentials.split(":")[0]
            masked_url = db_url.replace(credentials, f"{user}:****")
        else:
            masked_url = db_url
    else:
        masked_url = db_url
    
    logger.info(f"Database URL: {masked_url}")
    logger.info("=" * 60)


def main():
    """Main migration script."""
    logger.info("🚀 Starting database setup...")
    logger.info("")
    
    # Show config
    show_database_info()
    logger.info("")
    
    # Create tables
    if not create_tables():
        logger.error("Failed to create tables. Please check your database connection.")
        return
    
    logger.info("")
    
    # Verify tables
    if not verify_tables():
        logger.error("Failed to verify tables. Please check your database connection.")
        return
    
    logger.info("")
    logger.info("=" * 60)
    logger.info("✅ Database setup complete!")
    logger.info("=" * 60)
    logger.info("")
    logger.info("You can now start the application with: python main.py")


if __name__ == "__main__":
    main()
