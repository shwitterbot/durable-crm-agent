from app.extraction import DemoExtractor
from app.models import Draft


def test_demo_extracts_email_and_preserves_description_on_clarification():
    parser = DemoExtractor()
    first = parser.extract("Не работает печать накладной", Draft())
    assert first.email is None
    second = parser.extract("anna@example.com", first)
    assert second.email == "anna@example.com"
    assert second.description == first.description


def test_urgent_is_an_explicit_field():
    result = DemoExtractor().extract("Срочно исправить ошибку anna@example.com", Draft())
    assert result.priority == "urgent"
