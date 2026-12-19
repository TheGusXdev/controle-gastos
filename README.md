# Controle de gastos

Orçamento do mês pela regra 50/30/20 e uma caixinha de reserva com meta, no mesmo formato da planilha de gastos, mas num app para Windows.

## Como usar (Windows)

1. Abra a página [Releases](../../releases/latest) e baixe o **ControleGastos.exe**.
2. Dê dois cliques nele. Na primeira vez o Windows pode mostrar "O Windows protegeu o computador", porque o app não tem assinatura digital paga: clique em **Mais informações** e depois em **Executar assim mesmo**.
3. Clique em **Importar planilha** e escolha a sua planilha de gastos (.xlsx) para trazer os meses e a caixinha. Depois disso, é só lançar e editar pelo app.

Seus dados ficam só no seu computador, em `%APPDATA%\ControleGastos\data.json`, com uma cópia por dia na pasta `backups` (as 15 mais recentes).

## O que ele faz

- **Anos e meses**: o menu ao lado lista os anos (o atual e o próximo já aparecem, e dá para adicionar mais). Cada ano abre com os 12 meses e as abas extras daquele ano, com o resultado de cada um.
- **Abas extras**: "+ Nova aba" cria abas como Férias, 13º ou Viagem dentro de um ano, que podem começar com a receita e as despesas fixas de outra aba.
- **Cada mês ou aba** tem receita, despesa fixa, despesa variável e reserva. As barras mostram as despesas contra o limite de 50% (fixa) e 30% (variável) da receita, e a reserva contra o mínimo de 20%, que pode e deve ser passado, e o resultado diz se é para investir ou revisar. Um mês vazio oferece copiar a receita e as despesas fixas do último mês preenchido.
- **Reserva planejada**: a reserva financeira de cada mês é o que você planeja guardar. Quando guardar de verdade, aperte **Guardei** e o valor entra na caixinha como dinheiro real (dá para desfazer).
- **Caixinha**: tem o mesmo menu de anos e meses. Em cada mês aparecem o que entrou (incluindo as reservas aprovadas), os gastos essenciais e os variáveis tirados dela, e o que ainda está planejado. No topo: em caixa + planejado = previsto, e quanto falta para a meta.
- **Histórico**: só valores consolidados (a reserva conta apenas o que foi guardado de verdade). Gráfico de receita e saídas, gráfico de resultado e a rosca de para onde foi a receita, por mês de um ano ou em "Todos os anos", com a soma de cada ano e o total geral.
- **Cores**: cada categoria tem a sua cor, como na planilha: receita azul, despesa fixa vermelha, despesa variável amarela e reserva em azul-violeta (a cor ficou mais forte que o cinza da planilha para aparecer nos gráficos).
- **Importar planilha**: lê as abas no formato da planilha (títulos "Receita líquida mensal", "Despesa fixa", "Despesa variável", "Reserva financeira" com "Descrição" e "Valor" embaixo, e a aba da caixinha com "Minha meta"). Cada aba cai no ano certo (começa no ano atual e vira o ano quando o mês volta, como Dez → Jan); abas de 13º viram abas extras. Um mês que já existe é substituído; abas de modelo ou de resumo são puladas.
- **Atualização pelo app**: ao abrir, o app confere aqui no GitHub se saiu versão nova. Se saiu, aparece o botão **Atualizar agora**: ele baixa o .exe novo, troca o arquivo e reabre o app sozinho. Também dá para procurar em **Sobre**.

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
