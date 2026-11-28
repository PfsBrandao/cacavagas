# -*- coding: utf-8 -*-
"""Gera docs/bar.html a partir de docs/index.html (mesma página, modo bar). Correr depois de mudar index.html."""
import os
p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs")
h = open(os.path.join(p, "index.html"), encoding="utf-8").read()
h = h.replace('<html lang="pt">', '<html lang="pt" data-categoria="bar">', 1).replace("<title>CaçaVagas</title>", "<title>CaçaVagas Bar</title>", 1)
h = h.replace('<meta name="theme-color" content="#12262B">', '<meta name="theme-color" content="#2A1630">', 1)
open(os.path.join(p, "bar.html"), "w", encoding="utf-8").write(h)
print("bar.html gerado")
