# Controle de gastos

Orçamento do mês pela regra 50/30/20 e uma caixinha de reserva com meta, no mesmo formato da planilha de gastos, mas num app para Windows.

## Como usar (Windows)

1. Abra a página [Releases](../../releases/latest) e baixe o **ControleGastos.exe**.
2. Dê dois cliques nele. Na primeira vez o Windows pode mostrar "O Windows protegeu o computador", porque o app não tem assinatura digital paga: clique em **Mais informações** e depois em **Executar assim mesmo**.
3. Em **Configurações › Importar planilha**, escolha a sua planilha de gastos (.xlsx) para trazer os meses e a caixinha. Depois disso, é só lançar e editar pelo app.

Seus dados ficam só no seu computador, em `%APPDATA%\ControleGastos\data.json`, com uma cópia por dia na pasta `backups` (as 15 mais recentes).

## O que ele faz

- **Anos e meses**: o menu ao lado lista os anos (o atual e o próximo já aparecem, e dá para adicionar mais). Cada ano abre com os 12 meses e as abas extras daquele ano (como a do 13º), com o resultado de cada um.
- **Cada mês ou aba** tem receita, despesa fixa, despesa variável e reserva. As despesas têm limite (padrão 50% e 30% da receita) e a reserva tem mínimo (padrão 20%), que pode e deve ser passado. O resultado fica verde quando a reserva chegou ao mínimo e vermelho quando não chegou.
- **Reserva planejada**: a reserva de cada mês é o que você planeja guardar. Quando guardar de verdade, aperte **Guardei** e o valor entra na caixinha como dinheiro real (dá para desfazer).
- **Caixa**: mesmo menu de anos e meses. Mostra o que entrou (incluindo as reservas aprovadas), os gastos tirados dela e o que ainda está planejado. No topo: em caixa + planejado = previsto, e quanto falta para a meta.
- **Categorias de dívidas**: crie categorias como "Cartão de crédito" ou "Empréstimo", com nome e cor. Dentro delas você lança as compras, à vista ou parceladas, marcando se cada uma é essencial ou variável. Cada parcela aparece no mês certo, e o total do mês entra sozinho na despesa fixa (essenciais) ou variável, como uma linha só. O botão "Lançar dívida" aceita qualquer mês, inclusive dívidas antigas, e tem o modo "Já estou pagando": você informa o valor da parcela e quantas faltam. Clique numa dívida para editar ou excluir. Cada categoria pode ter dia de vencimento e um teto por mês (o app avisa a partir de 80%).
- **Caixas e metas** (na Caixa): diga onde o dinheiro está guardado (Nubank, Tesouro...) e crie caixas como "Reserva de emergência" (meta em meses de custo fixo) ou "Viagem, R$ 5.000 até 07/2027". O que você guarda enche as caixas em ordem; cada uma mostra quanto falta, quanto guardar por mês e quando fica pronta. Também dá para mandar um aporte direto para uma caixa.
- **Recorrentes** (em Categorias): contas que se repetem todo mês e entram sozinhas nos meses.
- **Planejamento**: vencimentos do mês e do próximo (com aviso das contas atrasadas e da semana), salário (bruto, com INSS e IR calculados, ou líquido) que entra sozinho todo mês, cálculo do 13º (1ª e 2ª parcelas, com aba própria para distribuir) e das férias (com 1/3 e venda de 10 dias, e aviso do salário menor nos meses seguintes), lançadas no mês em que caem na conta e distribuídas ali mesmo no Planejamento entre caixas, dívidas e gastos, diagnóstico do mês, previsão de 6 meses com simulador de compra parcelada e dívidas atrasadas: cadastre as dívidas em atraso (ex.: Serasa) com as propostas à vista e parceladas, e o app monta um plano que cabe no que sobra do mês.
- **Histórico**: só valores consolidados (a reserva conta apenas o que foi guardado de verdade), por mês de um ano ou em "Todos os anos", com a soma de cada ano.
- **Configurações**:
  - cores dos cards;
  - porcentagens: o padrão e regras que valem só onde você mandar (a partir de um mês, só em um mês, de um mês até outro, ou só numa aba extra);
  - importar planilha (.xlsx no formato da planilha original);
  - versão e atualização: ao achar versão nova, mostra **Baixar e atualizar** ou **Cancelar**. O app baixa o .exe novo, troca o arquivo e reabre sozinho.

## Android e sincronização

O mesmo app roda no celular Android: na página [Releases](../../releases/latest), baixe o **ControleGastos.apk** no celular e toque nele para instalar (o Android pede para permitir instalar apps desta fonte). O app avisa quando sai versão nova.

Para o PC e o celular ficarem com os mesmos dados, use **Configurações › Sincronizar** nos dois, com o mesmo repositório privado do GitHub (ex.: `TheGusXdev/controle-gastos-dados`) e o mesmo token. O token é um *fine-grained token* com acesso só a esse repositório e permissão **Contents: Read and write**. Cada aparelho continua funcionando sem internet e sincroniza sozinho a cada minuto e depois de cada mudança; para cada mês, categoria, caixa e configuração fica a versão mais nova.

O app Android fica em `android-app/` (Capacitor). A tela é a mesma `gastos/static/index.html`; o `android-app/src/backend.js` responde às rotas `/api/...` no próprio celular. Quando mudar uma função `clean_*` em `gastos/store.py`, mude a equivalente em `android-app/src/store.js` e atualize `tests/normalize_in.json` e `tests/normalize_out.json`: os testes dos dois lados conferem que limpam igual.

## Para desenvolvedores

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt     # no Windows: .venv\Scripts\pip
python ControleGastos.py                     # abre a janela
python -m gastos web                         # ou só o site em http://localhost:8000
python -m gastos importar planilha.xlsx      # importa pelo terminal
python -m pytest
```

O executável é gerado pelo GitHub Actions (`.github/workflows/build.yml`) a cada mudança na branch main, com PyInstaller, e publicado em Releases com a versão `v1.0.N`. É essa versão que o app compara para saber se há atualização.

Para a atualização pelo app funcionar, o repositório precisa ser público (o app baixa o release sem login). Nenhum dado pessoal fica no repositório: os valores entram só pela importação da planilha, no seu computador.
