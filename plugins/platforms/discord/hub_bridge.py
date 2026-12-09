"""Persistent Discord panel bridge for the hub process.

The gateway process no longer owns discord.py (hub split), so interactive
Views created there die after their interaction token expires. This module
hosts a *persistent* View (timeout=None) whose custom_id carries a stable
routing key (``panel:open``). Clicks on a message posted with this view are
dispatched by discord.py even after the hub restarts, because the view is
re-registered via ``client.add_view`` at attach time.

The view never talks to the gateway directly. Instead its ``on_click`` acks
ephemerally and routes the click to the owning gateway generation through the
existing generation-control channel (``invoke_button_callback``), then renders
the returned message spec into the ephemeral followup.
"""
from __future__ import annotations

import logging
from typing import Any, Callable, Coroutine, Dict, Optional

logger = logging.getLogger(__name__)

try:
    import discord  # type: ignore
    DISCORD_AVAILABLE = True
except Exception:  # pragma: no cover - defensive
    discord = None  # type: ignore
    DISCORD_AVAILABLE = False


def build_embed(spec: Optional[Dict[str, Any]]) -> Any:
    """Pure conversion of an embed spec dict into a discord.Embed."""
    if not DISCORD_AVAILABLE or discord is None:
        return None
    if not isinstance(spec, dict):
        return None
    embed = discord.Embed(
        title=spec.get("title"),
        description=spec.get("description"),
        color=spec.get("color", discord.Color.blue()),
    )
    for f in (spec.get("fields") or []):
        if not isinstance(f, dict):
            continue
        name = str(f.get("name", ""))
        if name == "icon_url":
            # icon_url is not a display field; never render it raw.
            continue
        embed.add_field(
            name=name,
            value=str(f.get("value", "")),
            inline=bool(f.get("inline", False)),
        )
    footer = spec.get("footer")
    if footer:
        embed.set_footer(text=str(footer))
    return embed


class PanelView:
    """Factory-ish container holding the persistent discord.ui.View subclass."""

    @staticmethod
    def make_view(
        button_label: str,
        button_custom_id: str,
        allowed_user_ids: Any,
        allowed_role_ids: Any,
        authorize: Callable[[Any], bool],
        invoke: Callable[[str, str, str], Coroutine[Any, Any, Any]],
        discord_mod: Any = None,
    ) -> Any:
        dm = discord_mod or discord
        if not DISCORD_AVAILABLE or dm is None:
            return None

        class _PanelView(dm.ui.View):
            def __init__(self):
                super().__init__(timeout=None)
                self._allowed_user_ids = allowed_user_ids
                self._allowed_role_ids = allowed_role_ids
                self._authorize = authorize
                self._invoke = invoke
                btn = dm.ui.Button(label=button_label or "Model wechseln",
                                  custom_id=button_custom_id or "panel:open",
                                  style=dm.ButtonStyle.primary)
                btn.callback = self._on_click
                self.add_item(btn)

            async def _on_click(self, interaction):
                try:
                    if not self._authorize(interaction):
                        await interaction.response.send_message(
                            "Not authorized.", ephemeral=True)
                        return
                    await interaction.response.send_message("Opening...", ephemeral=True)
                    msg = await interaction.original_response()
                    channel_id = str(getattr(interaction.channel, "id", "") or "")
                    user_id = str(getattr(interaction.user, "id", "") or "")
                    custom_id = button_custom_id or "panel:open"
                    try:
                        result = await self._invoke(channel_id, user_id, custom_id)
                    except Exception as exc:
                        logger.warning("panel invoke failed: %s", exc)
                        await interaction.edit_original_response(content=f"Error: {exc}")
                        return
                    await _render_result(interaction, result, self._invoke)
                except Exception as exc:
                    logger.warning("panel click handler failed: %s", exc)

        return _PanelView()


async def _render_result(interaction, result, invoke):
    if not isinstance(result, dict):
        result = {"kind": "message", "content": str(result)}
    kind = result.get("kind")
    if kind == "message":
        embed = build_embed(result.get("embed"))
        await interaction.edit_original_response(content=result.get("content"), embed=embed)
        return
    if kind in ("picker", "choice"):
        # Picker opening is handled by the adapter machinery invoked gateway-side;
        # here we just acknowledge.
        await interaction.edit_original_response(content="Picker geoeffnet.")
        return
    await interaction.edit_original_response(content=str(result))


def install(adapter: Any, invoke: Callable) -> Any:
    """Build the canonical persistent view (custom_id 'panel:open') and register
    it on the adapter's client. Returns the view instance (or None)."""
    view = PanelView.make_view(
        button_label="Model wechseln",
        button_custom_id="panel:open",
        allowed_user_ids=getattr(adapter, "_allowed_user_ids", None),
        allowed_role_ids=getattr(adapter, "_allowed_role_ids", None),
        authorize=getattr(adapter, "_authorize_component", None) or (lambda i: True),
        invoke=invoke,
    )
    client = getattr(adapter, "_client", None)
    if client is not None and hasattr(client, "add_view") and view is not None:
        try:
            client.add_view(view)
        except Exception as exc:
            logger.warning("add_view failed: %s", exc)
    return view


PANEL_BUTTON_ID = "panel:open"


def install_panel_view(adapter: Any, invoke_factory: Callable[[Any], Callable]) -> Any:
    return install(adapter, invoke_factory(adapter) if callable(invoke_factory) else invoke_factory)
