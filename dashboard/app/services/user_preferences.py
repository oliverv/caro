"""
User preferences service for language and theme settings.
"""

from typing import Literal
from sqlalchemy import Column, Integer, String, create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from pathlib import Path

Language = Literal["es", "en"]
Theme = Literal["light", "dark", "system"]

Base = declarative_base()


class UserPreference(Base):
    """Store user language and theme preferences."""
    __tablename__ = "user_preferences"

    user_id = Column(Integer, primary_key=True)
    language = Column(String(2), default="es", nullable=False)
    theme = Column(String(10), default="light", nullable=False)
    ui_language = Column(String(2), default="es", nullable=False)
    voice_language = Column(String(2), default="es", nullable=False)


# Database initialization (lazy — only when needed)
_db_path = None
_engine = None
_SessionLocal = None


def _get_db_path():
    global _db_path
    if _db_path is None:
        _db_path = Path(__file__).parent.parent.parent / "data" / "carolina.db"
        _db_path.parent.mkdir(parents=True, exist_ok=True)
    return _db_path


def _get_engine():
    global _engine
    if _engine is None:
        _engine = create_engine(f"sqlite:///{_get_db_path()}")
        Base.metadata.create_all(_engine)
    return _engine


def _get_session_local():
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(bind=_get_engine())
    return _SessionLocal


engine = None  # Lazy-loaded
SessionLocal = None  # Lazy-loaded


class UserPreferencesService:
    """Service for managing user preferences."""

    @staticmethod
    def get_preferences(user_id: int) -> dict:
        """Get user's language and theme preferences."""
        session_class = _get_session_local()
        with session_class() as session:
            pref = session.query(UserPreference).filter_by(user_id=user_id).first()
            if pref:
                return {
                    "language": pref.language,
                    "theme": pref.theme,
                    "ui_language": pref.ui_language,
                    "voice_language": pref.voice_language,
                }
            else:
                # Create default preferences
                default_pref = UserPreference(
                    user_id=user_id,
                    language="es",
                    theme="light",
                    ui_language="es",
                    voice_language="es",
                )
                session.add(default_pref)
                session.commit()
                return {
                    "language": "es",
                    "theme": "light",
                    "ui_language": "es",
                    "voice_language": "es",
                }

    @staticmethod
    def _upsert(user_id: int, **values) -> None:
        """Insert the preferences row if missing, then apply the update.

        A bare UPDATE is a silent no-op when the row does not exist yet
        (the member POSTs a preference before any page render creates
        the row), so always upsert.
        """
        session_class = _get_session_local()
        with session_class() as session:
            pref = session.get(UserPreference, user_id)
            if pref is None:
                pref = UserPreference(user_id=user_id)
                session.add(pref)
            for column, value in values.items():
                setattr(pref, column, value)
            session.commit()

    @staticmethod
    def set_language(user_id: int, language: Language) -> None:
        """Set user's interface language."""
        UserPreferencesService._upsert(user_id, ui_language=language)

    @staticmethod
    def set_theme(user_id: int, theme: Theme) -> None:
        """Set user's theme preference."""
        UserPreferencesService._upsert(user_id, theme=theme)

    @staticmethod
    def set_voice_language(user_id: int, language: Language) -> None:
        """Set user's voice recognition language."""
        UserPreferencesService._upsert(user_id, voice_language=language)

    @staticmethod
    def set_all_preferences(
        user_id: int,
        language: Language = None,
        theme: Theme = None,
        ui_language: Language = None,
        voice_language: Language = None,
    ) -> None:
        """Set multiple preferences at once."""
        updates = {}
        if language:
            updates["language"] = language
        if theme:
            updates["theme"] = theme
        if ui_language:
            updates["ui_language"] = ui_language
        if voice_language:
            updates["voice_language"] = voice_language

        if updates:
            UserPreferencesService._upsert(user_id, **updates)


# Singleton instance
user_preferences_service = UserPreferencesService()
