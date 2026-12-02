"""Modelo de plugin do Jarvis. Para ativar, copie para outro nome SEM o "_" na frente
(ex.: sites.py), edite e reinicie o Jarvis Agent."""

SITES = {
    "email": "https://mail.google.com",
    "agenda": "https://calendar.google.com",
    "banco": "https://www.exemplo.com.br",
}


def register(api):
    import webbrowser

    def abrir(inp):
        url = SITES.get(inp["site"])
        if not url:
            raise api.ToolError("site desconhecido")
        webbrowser.open(url)
        return f"Abri {inp['site']}."

    return [api.tool(
        "pc_site_favorito", "Abrindo site favorito",
        "Abre um dos sites favoritos do Breno: " + ", ".join(SITES) + ".",
        {"site": {"type": "string", "enum": sorted(SITES)}},
        abrir,
    )]
