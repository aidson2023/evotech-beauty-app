# Esmalteria Josy Charrine | EvoTech

Demonstração comercial não oficial e sem aprovação do estabelecimento. O catálogo, os preços, a equipe, as reservas e os valores semeados são exemplos fictícios. A galeria pública da Josy usa fotos fornecidas de seus trabalhos. A capa é ilustrativa. A marca visual é ilustrativa. Use somente dados fictícios durante a avaliação.

## Executar localmente

Requisitos: Node.js 24, Python 3.12 e MongoDB 8 em replica set, ou Docker com Compose.

1. Copie `.env.example` para `.env`. Preencha `ADMIN_EMAIL` com um endereço de teste e gere uma senha com pelo menos 14 caracteres. Para a avaliação local, use `APP_ENV=development`.
2. Com Docker, rode `docker compose up --build`. A aplicação fica em http://127.0.0.1:3000 e o MongoDB usa um volume independente. Fora do Docker, inicie o MongoDB no endereço configurado e rode `./scripts/install.sh` e `./scripts/start.sh`.
3. Acesse a página inicial ou o painel em http://127.0.0.1:3000/#/admin. As credenciais de inicialização somente criam a conta se ela ainda não existir.
4. Para revisão com alterações em tempo real, mantenha a API na porta 3000 e rode `npm run dev --prefix frontend`. Para usar o build completo em um ambiente de prévia, rode `npm run build --prefix frontend` e `npm run dev` na raiz. O comando de prévia escuta em todas as interfaces. Use o acesso público apenas com dados fictícios.

O navegador usa BRL e o calendário usa o fuso America/Sao_Paulo. O preço e os valores financeiros são persistidos como centavos inteiros. O manifesto e os ícones são servidos pela mesma origem do aplicativo.

## Revisão

| Tela | Desktop | Mobile |
| --- | --- | --- |
| Início | [Captura](docs/capturas/inicio-desktop.jpg) | [Captura](docs/capturas/inicio-mobile.jpg) |
| Agenda | [Captura](docs/capturas/agenda-desktop.jpg) | [Captura](docs/capturas/agenda-mobile.jpg) |
| Galeria | [Captura](docs/capturas/galeria-desktop.jpg) | [Captura](docs/capturas/galeria-mobile.jpg) |
| Perfil | [Captura](docs/capturas/perfil-desktop.jpg) | [Captura](docs/capturas/perfil-mobile.jpg) |
| Reagendamento administrativo | [Captura](docs/capturas/reagendamento-desktop.jpg) | [Captura](docs/capturas/reagendamento-mobile.jpg) |
| Personalização | [Captura](docs/capturas/personalizacao-desktop.jpg) | [Captura](docs/capturas/personalizacao-mobile.jpg) |
| Painel | [Captura](docs/capturas/painel-desktop.jpg) | [Captura](docs/capturas/painel-mobile.jpg) |

- **Área pública** — página inicial com portfólio da Josy, filtros de catálogo e galeria, profissionais, promoções, favoritos locais e orientação de instalação.
- **Reserva** — quatro etapas, horários individuais, intervalos, bloqueios, confirmação online, foto opcional e link privado. Estado, cancelamento e solicitação de reagendamento são consultados pelo link.
- **Sinal** — obrigatório ou oferecido como opcional, valor fixo ou percentual, prazo, envio de comprovante e aprovação manual. A demo suprime chaves Pix e exibe os canais oficiais de contato da Josy. O vencimento libera imediatamente a faixa na próxima leitura ou escrita. Enquanto um comprovante aguarda revisão, o horário fica ocupado.
- **Administração** — visão geral, filtros por data e profissional, períodos diário/semanal/mensal em lista, agendamento manual, cadastro de clientes, serviços, equipe, promoções e galeria, relatórios CSV e regras de visualização. O reagendamento administrativo consulta horários da profissional e data escolhidas e transfere a reserva em uma transação. O link, o sinal e os anexos são preservados. O perfil da cliente continua aceitando pedidos de reagendamento.
- **Personalização** — dados gerais, marca, logo, ícone, capa, textos principais, títulos das seções, botões, paleta, contatos, regras e ordem/visibilidade das seções, com prévia da identidade em edição. O restauro visual mantém o conteúdo operacional e os registros.
- **Persistência** — MongoDB para registros, sessões, históricos e controle atômico da agenda por profissional e dia. GridFS armazena WebP com versões de 480 e 960 pixels para fotos públicas maiores. O navegador reutiliza as versões públicas por URL e mantém comprovantes e fotos privadas fora do cache. Receitas de reservas são derivadas dos estados para evitar contagem dupla. A exclusão de dados de cliente anonimiza o histórico e remove os anexos associados.
- **PWA** — manifesto standalone, ícones PNG, instalabilidade quando oferecida pelo navegador, fallback offline e cache de recursos compilados. APIs e documentos de reserva não entram no cache offline. Se o dispositivo for compartilhado, limpe os dados do site para remover os links privados salvos no perfil local.

## Render e MongoDB Atlas

Crie um projeto/banco e um usuário do Atlas exclusivos da instalação. Dê ao usuário permissão de leitura e escrita apenas nesse banco e configure a lista de rede com os IPs de saída aplicáveis ao serviço Render. Configure `MONGO_URL` com a URI TLS do Atlas e `DB_NAME` com o nome do banco. Variáveis secretas devem ser inseridas no painel da hospedagem.

O Blueprint `render.yaml` usa Docker e plano gratuito. Configure `APP_ORIGIN` com a origem HTTPS exata, sem barra final. Preencha `ADMIN_EMAIL` e `ADMIN_PASSWORD` para criar a conta administrativa na primeira inicialização. `/health` verifica a conexão do banco.

### Acesso à demonstração

- Com `SEED_DEMO_DATA=true` e `DEMO_PUBLIC_ACCESS=true`, a URL abre diretamente na página inicial e não pede usuário ou senha de demonstração, mesmo que `DEMO_ACCESS_PASSWORD` ainda esteja configurada. O painel em `/#/admin` mantém o login por e-mail e senha.
- Para uma demonstração privada, defina `DEMO_PUBLIC_ACCESS=false` e, em produção, configure `DEMO_ACCESS_PASSWORD` com pelo menos 16 caracteres. A autenticação HTTP da demonstração privada usa o usuário `evotech` e é separada do login do painel. Se omitida, `DEMO_PUBLIC_ACCESS` equivale a `false`.
- A demonstração pública exibe o catálogo marcado como fictício e só aceita reservas simuladas. Chaves Pix são omitidas. Os links da Josy abrem seus canais oficiais de WhatsApp e Instagram. Consultar uma reserva exige o link privado, e a leitura dos comprovantes exige sessão administrativa.
- Ambos os modos de demonstração enviam `X-Robots-Tag: noindex, nofollow`. O arquivo `robots.txt` bloqueia o rastreamento da API administrativa e permite que rastreadores leiam a diretiva de desindexação na página inicial.
- A variável só afeta o modo demonstração e não exige migração. Use um banco dedicado à demo e publique apenas imagens e conteúdo fictícios ou aprovados.

O Render gratuito pode suspender o serviço por inatividade e levar tempo para atender a primeira requisição. O plano gratuito tem cotas, filesystem efêmero e restrições de rede. Verifique as cotas atuais do Render e do Atlas antes de uma apresentação. Os uploads ficam no GridFS e consomem a cota do Atlas. O aplicativo não gera tráfego para manter o serviço ativo.

Recuperação por e-mail é opcional. Fora da demo, configure `SMTP_HOST`, `SMTP_PORT` (padrão 465, TLS implícito), `SMTP_FROM`, `SMTP_USER` e `SMTP_PASSWORD`, se necessário. A recuperação também depende de `APP_ORIGIN`. Confirme se a hospedagem permite tráfego SMTP na porta configurada. Os links são de uso único por versão da conta, expiram em 20 minutos e invalidam sessões anteriores após a troca de senha.

Para a transição autorizada, interrompa o uso da demo, limpe os dados fictícios em **Conta → Limpar dados fictícios** e reinicie com `SEED_DEMO_DATA=false`. Prefira um banco novo para cada instalação real. Configure a comunicação, agenda, preços, políticas e identidade aprovados antes de receber clientes. O controle de sessão usa tokens aleatórios opacos com hash no banco, dispensando um segredo JWT. GridFS é o backend de armazenamento.

## Verificação

```sh
TEST_MONGO_URL='mongodb://127.0.0.1:27017/?directConnection=true&replicaSet=rs0' .venv/bin/python -m pytest -q
npm run build --prefix frontend
docker compose config
docker build -t evotech-beauty:review .
```

O Compose inicializa um replica set local de um nó no volume existente. Em um servidor MongoDB independente já configurado, habilite e inicialize o replica set antes de transferir reservas entre agendas.

Com a demonstração local da Josy em execução e o Chromium instalado, rode os testes de redirecionamento com `BOOKING_TEST_URL=http://127.0.0.1:3000 CHROMIUM_PATH=/usr/bin/chromium npm run test:booking --prefix frontend`. Os testes interceptam o WhatsApp e simulam as respostas da criação de reservas.

Os testes de integração criam um banco descartável com nome aleatório. A conexão precisa ter permissão para criar e remover esse banco. Nunca aponte o comando para um ambiente de clientes.

## Limitações para a revisão

- A definição simultânea de folga/feriado para várias agendas exige criar o bloqueio em cada agenda.
- O painel calcula faturamento pela data do atendimento e considera o valor integral ao concluir o serviço. Um sinal já aprovado continua contabilizado após cancelamento. Estorno e conciliação bancária precisam de tratamento externo. Promoções publicadas são informativas.
- O histórico exportável é baseado nas reservas do período. A limpeza demonstrativa remove cadastros e anexos privados vinculados, mas não coleta arquivos públicos órfãos nem redefine personalizações.
- A prévia de personalização cobre a identidade da página inicial. O manifesto é dinâmico, mas o ícone de um PWA já instalado pode demorar a atualizar conforme o navegador.
- Testar instalação em aparelhos reais Android e iOS, SMTP com um provedor autorizado e a configuração de uma instância Render/Atlas antes de uma liberação comercial.
