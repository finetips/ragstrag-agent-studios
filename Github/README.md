# RAG Agent Studios

Plataforma para criação de agentes de IA baseados em documentos PDF.

## Como Publicar no Render.com

### Passo 1: Criar Conta no GitHub
1. Acesse https://github.com
2. Crie uma conta gratuita

### Passo 2: Criar Repositório
1. Clique em "New" (novo repositório)
2. Nome: rag-agent-studios
3. Selecione "Public"
4. Clique em "Create repository"

### Passo 3: Enviar Arquivos
1. Clique em "uploading an existing file"
2. Arraste TODA a pasta "Github" (renomeie para "rag-agent-studios")
3. Clique em "Commit changes"

### Passo 4: Criar Conta no Render
1. Acesse https://render.com
2. Crie uma conta gratuita
3. Clique em "New +" → "Web Service"
4. Conecte sua conta do GitHub
5. Selecione o repositório "rag-agent-studios"

### Passo 5: Configurar
1. Name: rag-agent-studios
2. Runtime: Python
3. Build Command: `cd backend && pip install -r requirements.txt`
4. Start Command: `cd backend && uvicorn main:app --host 0.0.0.0 --port $PORT`
5. Clique em "Create Web Service"

### Passo 6: Acessar
1. Aguarde o deploy (2-5 minutos)
2. Acesse o link fornecido pelo Render

## Solução de Problemas

### Erro: "Common ways to troubleshoot your deploy"

**Causa 1: Falha no build**
- Verifique se todos os arquivos foram enviados
- O logs do deploy mostram qual arquivo está faltando

**Causa 2: Falha no start**
- Verifique se o Python está configurado corretamente
- A variável $PORT deve ser usada

**Causa 3: Dependências faltando**
- O requirements.txt deve estar na pasta backend

### Como Ver Logs
1. No Render, clique no seu serviço
2. Clique na aba "Logs"
3. Veja o erro específico

### Como Corrigir
1. Faça as correções no código
2. Faça push para o GitHub
3. O Render redeploya automaticamente

## Como Usar
1. Acesse o site
2. Clique em "Configurar Modelos"
3. Adicione sua API key (OpenAI, Groq, etc.)
4. Crie um novo chat
5. Envie seus PDFs
6. Faça perguntas sobre os documentos

## Observações
- Na versão gratuita, o site "dorme" após 15 min sem uso
- Para manter ativo, use um serviço como UptimeRobot
- API keys ficam criptografadas e seguras
