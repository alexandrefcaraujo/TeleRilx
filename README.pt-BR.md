# TeleRilx

App web local que se conecta à **sua própria conta do Telegram** e baixa os vídeos dos seus
grupos e canais **com nomes limpos e em ordem**.

[English version](README.md)

## Por quê

Canais de curso costumam postar dezenas de vídeos com nomes como `10.mp4`, com o caminho do PC
de quem enviou ou cheios de emojis e créditos "By @canal". Baixando na mão, você perde a ordem e
os nomes. O TeleRilx lê a legenda e os dados de cada vídeo, monta um nome previsível como
`004 - 05 - Grammar Hacks (Part I) - 1.mp4` e baixa tudo em segundo plano.

## Funcionalidades

- **Login com a sua conta** (telefone → código → 2FA) pela API oficial MTProto ([Telethon](https://github.com/LonamiWebs/Telethon)). A sessão fica só no seu computador.
- **Lista de grupos e canais**, com busca e filtro pelas suas pastas do Telegram.
- **Vídeos de cada chat**: nome original, legenda, duração, tamanho e data, paginados, do mais antigo para o mais novo.
- **Documentos e materiais de apoio**: um seletor mostra *Vídeos*, *Documentos* (PDF, ZIP, RAR, PPTX, DOCX, XLSX…) ou os dois. Cada documento recebe o número do vídeo anterior (`003 - Aula 3.mp4`, `003.1 - Slides.pdf`; `000.1` antes do primeiro vídeo), então o material fica ao lado da aula e a numeração dos vídeos não muda. Vídeos enviados como arquivo genérico (`.mkv`/`.avi` sem o atributo de vídeo) aparecem como documentos, marcados *vídeo (arquivo)*. A extensão vem do nome original ou do tipo do arquivo. Abrir um chat lê só a página visível; a numeração exata é calculada na hora de baixar.
- **Regra de nomes** com prévia: legenda → nome original → `video_<id>`, prefixo `001 -` e tratamento de nomes repetidos.
- **Limpeza de nomes**: remove emojis (inclusive compostos, bandeiras e 1️⃣), símbolos e créditos, converte letras estilizadas (𝐀𝐮𝐥𝐚) e garante nomes válidos no Windows. Mantém acentos.
- **Fila de downloads em segundo plano**: downloads paralelos, progresso ao vivo (SSE), novas tentativas com espera crescente e respeito ao `FLOOD_WAIT` do Telegram.
- **Retomada**: grava como `.part` e só renomeia quando termina; downloads interrompidos continuam do último bloco e arquivos prontos são pulados e nunca sobrescritos.
- **Uma pasta por chat**: grupos com o mesmo título ficam em pastas separadas (`Título`, `Título (2)`).
- **Histórico de downloads**: os vídeos concluídos ficam registrados (por chat e mensagem) num banco SQLite local, então o app sabe o que você já tem mesmo que o arquivo seja renomeado ou movido para outra pasta ou HD. Vídeos baixados antes do histórico existir são reconhecidos no disco (mesmo nome em qualquer regra, com ou sem o prefixo `001 -`, e exatamente o mesmo tamanho) e entram nele.
- **O que já foi baixado, na hora**: um ✓ em cada vídeo baixado, que aparece sozinho quando um download da fila termina; filtro "só não baixados"; "120 de 280 baixados" no resumo. "Baixar todos" pula os já baixados sem nem colocá-los na fila (a não ser que você marque *baixar de novo*).
- **Fila persistente**: os pendentes sobrevivem a um reinício do servidor.
- **Testado**: 133 testes com pytest, rodando no GitHub Actions a cada push.

## Como rodar

1. Crie um app em <https://my.telegram.org> → *API development tools* (qualquer nome, plataforma "Desktop") e copie o `API_ID` e o `API_HASH`.
2. Na raiz do projeto (Windows/PowerShell):
   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   copy .env.example .env   # depois edite o .env
   cd backend
   uvicorn app.main:app --host 127.0.0.1 --port 8000 --timeout-graceful-shutdown 3
   ```
3. Abra <http://127.0.0.1:8000> e faça login. O código chega no seu app do Telegram.

Configuração, testes e o script de renomear estão no [README em inglês](README.md#configuration-env).

## Segurança

- O servidor escuta só em `127.0.0.1`. Não exponha na rede.
- `data/*.session` dá **acesso total à sua conta do Telegram**. Está no `.gitignore`; nunca compartilhe.
- Nunca passe o código de login para ninguém.

## Aviso

O TeleRilx é uma ferramenta pessoal para baixar mídia **a que você já tem acesso** na sua conta
do Telegram. Você é o único responsável pelo uso: respeite os
[Termos de Serviço do Telegram](https://telegram.org/tos), os direitos autorais e os direitos dos
donos do conteúdo. Baixar ou redistribuir material protegido sem autorização pode ser ilegal. Este
projeto não tem relação com o Telegram nem é endossado por ele.

## Licença

[MIT](LICENSE)
