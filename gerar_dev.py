# -*- coding: utf-8 -*-
"""Gera docs/dev/index.html a partir de docs/index.html (mesma página, modo dev). Correr depois de mudar index.html."""
import os
p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs")
h = open(os.path.join(p, "index.html"), encoding="utf-8").read()
h = h.replace('<html lang="pt">', '<html lang="pt" data-categoria="dev">', 1)
h = h.replace("<title>CaçaVagas</title>", "<title>CaçaVagas Dev</title>", 1)
h = h.replace('<meta name="theme-color" content="#12262B">', '<meta name="theme-color" content="#0E1A2B">', 1)
h = h.replace("<h1>CaçaVagas</h1>", "<h1>CaçaVagas Dev</h1>", 1)
os.makedirs(os.path.join(p, "dev"), exist_ok=True)
open(os.path.join(p, "dev", "index.html"), "w", encoding="utf-8").write(h)
print("dev/index.html gerado")
