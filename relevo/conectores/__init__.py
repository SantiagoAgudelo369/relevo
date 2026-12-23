"""Conexiones listas. Cada una es delgada a propósito: lo que falte se pide con `.pedir(metodo, ruta, json=...)`."""
from .correo import Correo
from .crm import GoHighLevel, HubSpot, Kommo
from .mensajes import Telegram, WhatsApp

__all__ = ["Correo", "GoHighLevel", "HubSpot", "Kommo", "Telegram", "WhatsApp"]
