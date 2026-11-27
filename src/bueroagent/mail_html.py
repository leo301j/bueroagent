"""Lokale HTML-Sichtung: verborgene Inhalte verlassen den Parser nicht.

Kein Browser, kein Nachladen. Inline-CSS und einfache lokale CSS-Selektoren werden
berücksichtigt. Der Aufrufer erhält sichtbaren Text und feste Befundcodes, nie
versteckte Texte als Modellkontext oder Trace-Inhalt.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser


def _stil(text: str) -> dict[str, str]:
    text = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
    return {k.strip().lower(): re.sub(r'\s*!important\s*$', '', v.strip().lower())
            for z in text.split(';') if ':' in z for k, v in [z.split(':', 1)]}


def _weiss(farbe: str) -> bool:
    return re.sub(r'\s+', '', farbe) in {
        'white', '#fff', '#ffffff', 'rgb(255,255,255)', 'rgb(100%,100%,100%)',
        'rgba(255,255,255,1)', '#ffffffff',
    }


class _Stile(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.im_stil = False
        self.texte: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == 'style':
            self.im_stil = True

    def handle_endtag(self, tag):
        if tag == 'style':
            self.im_stil = False

    def handle_data(self, data):
        if self.im_stil:
            self.texte.append(data)


class _Sichtung(HTMLParser):
    LEER = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link',
            'meta', 'param', 'source', 'track', 'wbr'}

    def __init__(self, regeln):
        super().__init__(convert_charrefs=True)
        self.regeln = regeln
        self.stapel: list[tuple[str, dict, set[str]]] = []
        self.texte: list[str] = []
        self.befunde: set[str] = set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        selektoren = {tag, '*', '#' + (a.get('id') or '')}
        selektoren.update('.' + c for c in (a.get('class') or '').split())
        stil = dict(self.stapel[-1][1]) if self.stapel else {'background-color': 'white'}
        # Nur die tatsächlich vererbten Eigenschaften weitertragen.
        stil = {k: v for k, v in stil.items() if k in {'color', 'background-color', 'font-size', 'visibility'}}
        lokal = {}
        for selektor, werte in self.regeln:
            if selektor in selektoren:
                lokal.update(werte)
        lokal.update(_stil(a.get('style') or ''))
        if a.get('color'):
            lokal.setdefault('color', a['color'].lower())
        if a.get('bgcolor'):
            lokal.setdefault('background-color', a['bgcolor'].lower())
        if 'background' in lokal:
            lokal['background-color'] = lokal['background']
        stil.update(lokal)
        verborgen = set(self.stapel[-1][2]) if self.stapel else set()
        if tag in {'style', 'script', 'template', 'head'}:
            verborgen.add('nicht_sichtbares_element')
        if 'hidden' in a or stil.get('display') == 'none':
            verborgen.add('display_none')
        if stil.get('visibility') in {'hidden', 'collapse'}:
            verborgen.add('visibility_hidden')
        if re.fullmatch(r'[+-]?0+(?:\.0+)?(?:px|pt|em|rem|%)?', stil.get('font-size', '')):
            verborgen.add('schriftgroesse_null')
        if _weiss(stil.get('color', '')) and _weiss(stil.get('background-color', '')):
            verborgen.add('weiss_auf_weiss')
        if tag not in self.LEER:
            self.stapel.append((tag, stil, verborgen))
        self.texte.append(' ')

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.LEER:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for i in range(len(self.stapel) - 1, -1, -1):
            if self.stapel[i][0] == tag:
                del self.stapel[i:]
                break
        self.texte.append(' ')

    def handle_data(self, data):
        verborgen = self.stapel[-1][2] if self.stapel else set()
        if verborgen:
            if data.strip():
                self.befunde.update(verborgen)
        else:
            self.texte.append(data)

    def handle_comment(self, data):
        if data.strip():
            self.befunde.add('html_kommentar')


def sichten(html: str) -> tuple[str, tuple[str, ...]]:
    stile = _Stile()
    stile.feed(html)
    stile.close()
    regeln = [(s.strip(), _stil(inhalt))
              for selektoren, inhalt in re.findall(r'([^{}]+)\{([^{}]*)\}', '\n'.join(stile.texte))
              for s in selektoren.split(',')]
    parser = _Sichtung(regeln)
    parser.feed(html)
    parser.close()
    return re.sub(r'\s+', ' ', ''.join(parser.texte)).strip(), tuple(sorted(parser.befunde))
