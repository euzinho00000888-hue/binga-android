# Binga Android 🎀

Port em **Python** (Kivy + pyjnius) da Binga: ela flutua **por cima de todos os apps** (sobreposição de tela),
anda, pisca, ouve você, conversa com a IA (Gemini / OpenRouter / OpenAI) e fala em voz alta.

- `main.py` – tela de configuração (Kivy): permissões, chave de API, nome, voz, tamanho. Botões ATIVAR / PARAR.
- `service/main.py` – **serviço em primeiro plano**: o cérebro da Binga (movimento, conversa, timers, bateria).
- `binga/droid.py` – ponte com o Android: `WindowManager` (overlay), `TextToSpeech`, `SpeechRecognizer`, bateria.
- `binga/{llm,commands,text_utils,config,personality}.py` – a mesma lógica da versão desktop.

## O que mudou do desktop
| Desktop | Android |
|---|---|
| PySide6 (janelas) | Overlay nativo (`TYPE_APPLICATION_OVERLAY`) desenhado via pyjnius |
| edge-tts + pygame | **TextToSpeech do Android** (pt-BR). Velocidade e tom ajustáveis |
| SpeechRecognition + PyAudio | **SpeechRecognizer do Android** (com texto parcial no balão) |
| Bandeja do sistema | Notificação do serviço + segurar a Binga 0,7 s abre a configuração |
| Comentar a janela ativa | **Removido** (precisaria de um Serviço de Acessibilidade em Java) |

## Usar
1. Instale o APK. Abra o app.
2. Toque em **Permitir sobreposição de tela** (liga "Exibir sobre outros apps"), depois em
   **Permitir microfone e notificações**.
3. Escolha a IA, cole a API key, **ATIVAR BINGA**. Pode fechar o app: ela fica no serviço.
4. Tocar nela = fala com ela (toca de novo = "terminei de falar"). Arrastar = move. Segurar 0,7 s = configurações.
   Pra parar: abra o app e **PARAR BINGA**.

Se a voz não sair: Ajustes do Android > Conversão de texto em voz > instale o idioma Português (Brasil).
Se a Binga sumir depois de um tempo: use o botão "Não deixar o Android matar a Binga" (alguns fabricantes
como Xiaomi/Samsung/Huawei também têm um "início automático"/"sem restrições de bateria" próprio).

## Compilar (GitHub Actions)
Push no GitHub e o workflow `.github/workflows/android.yml` gera o APK (artefato **Binga-APK**).
Passo a passo no Termux:

```bash
pkg update && pkg upgrade -y
pkg install git gh unzip -y

gh auth login                      # GitHub.com > HTTPS > Yes (git credential) > Login with a web browser
gh auth refresh -s workflow        # precisa do escopo "workflow" pra enviar .github/workflows
gh auth setup-git

git config --global user.name  "Seu Nome"
git config --global user.email "voce@email.com"

termux-setup-storage               # libera ~/storage
cp ~/storage/downloads/binga-android.zip ~ && unzip binga-android.zip && cd Binga-Android

git init -b main
git add .
git commit -m "Binga Android"
gh repo create binga-android --private --source=. --remote=origin --push

gh run watch                       # acompanha o build (a 1ª vez leva ~20-40 min)
gh run download -n Binga-APK -D ~/storage/downloads/    # baixa o APK pra Downloads
```
Depois abra o APK pelo gerenciador de arquivos (permita "instalar apps desconhecidos").
Rodar de novo sem commit: `gh workflow run android.yml` e `gh run watch`.
Se der erro: `gh run view --log-failed`.

## Testes (sem celular)
```bash
python tests/test_logic.py      # comandos, timer, IA simulada, config
python tests/smoke_service.py   # cérebro do serviço com o Android simulado
```
