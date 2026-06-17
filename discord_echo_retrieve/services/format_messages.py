"""Formateo de mensajes crudos de Discord para el prompt de RegexSearch.

Portado de v1: reemplaza menciones <@ID> por @nombre y arma un transcript legible.
Opera sobre instancias de DiscordMessage ya recuperadas (sin tocar la BD).
"""

import re
from typing import List

from shared import discord_models as models

from shared.logging_config import get_logger

logger = get_logger(module_name="format_messages", DIR="DiscordEchoRetrive")


def replace_mentions(text, mapping):
    if not text:
        return ""
    return re.sub(r"<@!?(\d+)>", lambda m: f"@{mapping.get(m.group(1), 'usuario_desconocido')}", text)


def format_messages(messages_records: List[models.DiscordMessage]) -> str:
    user_map = {str(msg.user_id): msg.user_name for msg in messages_records}
    msg_map = {msg.id: msg for msg in messages_records}

    TEMPLATE_1 = "User: {user_name}  | Date: {date}\nContent: {content}\n\n"
    TEMPLATE_2 = "User: {user_name}  | Date: {date} | Reply to: {reply_to_name}\nContent: {content}\n\n"

    final_transcript = []
    for obj in messages_records:
        try:
            clean_content = replace_mentions(obj.content, user_map)
            date_str = obj.message_create_at.strftime("%d/%m/%Y %H:%M")

            if obj.reply_to:
                parent_msg = msg_map.get(obj.reply_to)
                reply_name = parent_msg.user_name if parent_msg else "usuario_en_hilo_anterior"
                msg_text = TEMPLATE_2.format(
                    user_name=obj.user_display_name,
                    date=date_str,
                    reply_to_name=reply_name,
                    content=clean_content,
                )
            else:
                msg_text = TEMPLATE_1.format(
                    user_name=obj.user_display_name,
                    date=date_str,
                    content=clean_content,
                )
            final_transcript.append(msg_text)
        except Exception as e:
            logger.error(f"Error procesando mensaje {obj.id}: {e}")

    return "".join(final_transcript)
