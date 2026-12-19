# Controle de gastos

Orçamento do mês pela regra 50/30/20 e uma caixinha de reserva com meta, no mesmo formato da planilha de gastos, mas num app para Windows.

## Como usar (Windows)

1. Abra a página [Releases](../../releases/latest) e baixe o **ControleGastos.exe**.
2. Dê dois cliques nele. Na primeira vez o Windows pode mostrar "O Windows protegeu o computador", porque o app não tem assinatura digital paga: clique em **Mais informações** e depois em **Executar assim mesmo**.
3. Clique em **Importar planilha** e escolha a sua planilha de gastos (.xlsx) para trazer os meses e a caixinha. Depois disso, é só lançar e editar pelo app.

Seus dados ficam só no seu computador, em `%APPDATA%\ControleGastos\data.json`, com uma cópia por dia na pasta `backups` (as 15 mais recentes).

## O que ele faz

- **Meses**: cada mês (e cada 13º, se quiser separado) tem receita, despesa fixa, despesa variável e reserva. As barras mostram quanto de cada uma foi usado contra a meta de 50%, 30% e 20% da receita, e o resultado do mês diz se é para investir ou revisar. Um mês novo pode começar com as despesas fixas de outro.
- **Caixinha**: o que foi guardado, os gastos essenciais e os variáveis tirados dela, o saldo e quanto falta para a meta.
- **Histórico**: os meses lado a lado e o resultado acumulado.
- **Importar planilha**: lê as abas no formato da planilha (títulos "Receita líquida mensal", "Despesa fixa", "Despesa variável", "Reserva financeira" com "Descrição" e "Valor" embaixo, e a aba da caixinha com "Minha meta"). Um mês com o mesmo nome é substituído; abas de modelo ou de resumo são puladas.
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
