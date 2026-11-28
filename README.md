# CaçaVagas (nuvem)

Procura vagas de Química Analítica na Europa de hora a hora, sem precisar de PC ligado.

- **Onde corre:** GitHub Actions (`.github/workflows/procurar.yml`), de hora a hora.
- **Dados:** guardados no Supabase, só acessíveis com a chave (segredo `CHAVE`).
- **Email imediato:** vagas ⭐ perfeitas — todas as de Portugal, e as de fora de Portugal com ajuda à relocalização (no Reino Unido também tem de patrocinar visto).
- **Resumo diário (~8h):** as restantes vagas boas e os problemas com as fontes.
- **Vagas que pedem PhD:** ficam escondidas e sem email; aparecem na página com a opção "mostrar vagas que pedem PhD".
- **Fontes:** portais de carreiras de ~58 empresas e instituições (farmacêutica, química, alimentar, instrumentação, laboratórios, investigação), LinkedIn, AcademicTransfer, Nature Careers, jobRxiv, Net-Empregos. As fontes que falham 3 vezes seguidas ficam em pausa 7 dias e aparecem no resumo diário.
- **Página:** `docs/index.html`, publicada pelo GitHub Pages em `https://<utilizador>.github.io/cacavagas/`.

## Configuração (uma vez)

1. **Settings → Secrets and variables → Actions → New repository secret**:
   - `CHAVE` — a chave de acesso
   - `GMAIL_APP_PASSWORD` — palavra-passe de aplicação do Gmail (16 letras)
   - `EMAIL` — o endereço Gmail (envia e recebe)
   - `JOOBLE_CHAVE` — opcional
2. **Settings → Pages → Build and deployment**: *Deploy from a branch*, `main`, pasta `/docs`.
3. **Actions → Procurar vagas → Run workflow** para a primeira pesquisa.

## Afinar

- `perfil.json` — palavras de pesquisa, exclusões, competências do CV, `anos_max`, `aceitar_gmp`.
- `empresas.json` — empresas e respetivos portais (workday, smartrecruiters, icims, greenhouse, lever, pagina, link).
