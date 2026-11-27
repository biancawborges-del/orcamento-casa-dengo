# Orçamento Bianca + Thais

Site do orçamento conjunto: contas do mês (recorrentes, parceladas e pontuais), distribuição da sobra,
metas da Caixinha, Casa Dengo e "Fechar mês" (baixa a planilha do mês).

- **Hospedagem:** GitHub Pages (grátis)
- **Banco de dados e login:** Supabase (plano gratuito)
- Sem etapa de build: são arquivos estáticos (`index.html`, `db.js`, `config.js`, `img/`).

## Configuração (uma vez só)

### 1. Supabase
1. Crie uma conta em <https://supabase.com> e um projeto novo (plano Free, região São Paulo).
2. **SQL Editor → New query**: cole o conteúdo de `supabase/01-estrutura.sql`,
   **troque os dois e-mails** pelos de vocês e clique em **Run**.
3. Ainda no SQL Editor, rode o arquivo `02-dados.sql` que o Claude entregou à parte (traz os dados que já estavam no site). **Ele não fica no repositório**, porque o repositório é público.
4. **Authentication → Users → Add user → Create new user**: crie um usuário para cada uma
   (e-mail + senha, marcando "Auto Confirm User").
5. **Authentication → Sign In / Providers → Email**: desligue **"Allow new users to sign up"**,
   para ninguém mais conseguir criar conta.
6. **Authentication → URL Configuration → Site URL**: coloque o endereço do site no GitHub Pages
   (ex.: `https://SEU-USUARIO.github.io/orcamento-casa-dengo/`). É para o link de "Esqueci a senha" voltar para o site.
7. **Project Settings → API**: copie a **Project URL** e a chave **anon public** para o arquivo `config.js`.

### 2. GitHub Pages
**Settings → Pages → Build and deployment → Source: Deploy from a branch → Branch: `main` / `(root)` → Save.**
Em um ou dois minutos o site fica no ar em `https://SEU-USUARIO.github.io/orcamento-casa-dengo/`.

## Segurança
- O código do site é público (repositório público), mas **os dados não**: ficam no Supabase e só
  quem está logado **e** está na tabela `members` consegue ler ou alterar (regras de segurança do banco).
- A chave "anon" do `config.js` é feita para ficar pública; ela sozinha não dá acesso a nada.
- Nunca coloque a chave **service_role** neste repositório.

## Estrutura dos dados
Tabela `docs` com um JSON por registro (`path` = `coleção/id`):
`months`, `bills`, `dist`, `caixa`, `casa`, `config`.
