def _recortar_prolijo(texto, max_chars=180):
    texto = " ".join(texto.split())
    if len(texto) <= max_chars:
        return texto
    cortado = texto[:max_chars].rsplit(" ", 1)[0].strip()
    return (cortado or texto[:max_chars].strip()) + "..."


def parse_text_structure(raw_text, _entities=None):
    if not raw_text:
        return "", "", ""

    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    if not lines:
        return "", "", ""

    # 1. Título: primera línea útil
    title = " ".join(lines[0].split())

    # Sin más líneas: nota corta
    if len(lines) == 1:
        subtitle = _recortar_prolijo(title, 160)
        body_html = f"<p>{html.escape(title)}</p>"
        return title, subtitle, body_html

    # 2. Breve descripción: segunda línea (o primer párrafo de desarrollo) recortada
    subtitle = _recortar_prolijo(lines[1], 190)

    # 3. Cuerpo completo: desarrollo a partir de la segunda línea
    body_lines = [" ".join(line.split()) for line in lines[1:]]
    body_html = "".join(f"<p>{html.escape(p)}</p>" for p in body_lines)

    return title, subtitle, body_html
