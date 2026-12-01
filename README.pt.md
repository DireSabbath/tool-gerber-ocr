> [English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [日本語](README.ja.md) | [Português](README.pt.md) | [한국어](README.ko.md) | [العربية](README.ar.md) | [Русский](README.ru.md) | [Italiano](README.it.md)

# Exportação OCR de designadores de serigrafia Gerber

Janela de programa independente (não é um navegador): após importar um Gerber RS-274X, primeiro confira a orientação da placa e marque as camadas, depois selecione com retângulo as pastilhas idênticas para extrair coordenadas, apague os painéis extras e mantenha só um, abra "Correção ao vivo do OCR de designadores" para reconhecer os designadores da serigrafia e por fim exporte. Barra de camadas à esquerda, barra de coordenadas à direita; a largura das duas colunas se ajusta ao conteúdo ao carregar, e a tela de pré-visualização dá zoom e arrasta como o Yuhua GerView.

1. **Arquivo → Abrir arquivo** (RS-274X / `.gbx`, incluindo `to`/`ts` sem extensão), confirme a face superior/inferior e marque as camadas necessárias
2. Na camada de pastilhas/pasta de solda, **selecione com retângulo as pastilhas idênticas** para extrair coordenadas; depois de marcar uma região, use o menu de contexto **Manter apenas o painel selecionado** para remover os outros painéis
3. **Arquivo → OCR de designadores** abre "Correção ao vivo do OCR de designadores": marque **Rotulagem automática** para varrer a serigrafia (C63, U11…) e fixá-la nos componentes; desmarcado, só os gráficos são exibidos e você digita o designador após clicar. F1/F2 anterior/próximo
4. **Arquivo → Exportar** CSV, Excel, PDF do desenho de designadores

As placas de exemplo (`111/`, `DS2L02196A/`, `灯板.gbx`) não estão na árvore do Git; veja `business-gerber-data.zip` em "Recursos de referência / arquivos grandes" abaixo. Depois de extraí-lo na raiz do repositório, a janela carrega `DS2L02196A` automaticamente ao iniciar.

## Escopo

Apenas quatro etapas: importar o Gerber RS-274X e confirmar orientação/camadas → selecionar pastilhas, extrair coordenadas e manter um único painel → correção ao vivo do OCR de designadores (a rotulagem automática pode ser ligada e desligada) → exportar CSV / Excel / PDF do desenho de designadores.

Não inclui programação SMT, MES, bibliotecas de componentes, alimentadores, ensino de máquina, operações de camada Yamaha/ODB/DXF/furação/lista de conexões/CAM, nem interface web.

## Instalação

```bash
sudo apt-get install -y tesseract-ocr
pip install -r requirements.txt
```

## Janela de programa independente

```bash
python -m gerber_ocr
# 或
python -m gerber_ocr serve --samples .
```

O título da janela é `Gerber 位号识别`: tela Gerber preta, pastilhas magenta, serigrafia branca, mira branca em toda a janela (ponto vermelho na interseção), HUD no canto superior esquerdo (coordenadas/zoom/**positivo negativo**/**camada de coordenadas**). A barra de menus superior é **Arquivo / Exibir / Camada / Editar / OCR de designadores**. O menu Arquivo contém Abrir arquivo / Limpar camadas / OCR de designadores / Exportar / Para a área de transferência. **Abrir arquivo** mostra "Importar arquivo" (Gerber RS-274X, várias camadas podem ser escolhidas); após importar, apenas as camadas são carregadas, as coordenadas não são extraídas e o OCR não roda automaticamente. Use primeiro a visualização para confirmar a face superior/inferior e marque à esquerda a camada de pastilhas ou de pasta de solda; o clique direito na camada permite **positivo/negativo de uma camada, girar, espelhar, deslocar**. Depois de selecionar com retângulo pastilhas idênticas, clique direito **Extrair coordenadas das pastilhas selecionadas**, ou use o menu Editar **Selecionar pastilhas idênticas** / **Placa de LED redonda** / **Extrair coordenadas de pastilhas idênticas a 45° 1/2** / **Girar camada 90°** / **Aplicar coordenadas do centro da pastilha a componentes idênticos**. **Selecionar pastilhas idênticas** amplia o realce por tamanho (L/A) e não trata o retângulo inteiro como um único encapsulamento, o que perderia a maior parte das pastilhas; **Placa de LED redonda** extrai com um clique os LEDs de todos os ângulos como o Yuhua faz (ângulo diagonal 2); o menu Camada e o clique direito permitem **Girar 90°**. Quando há coordenadas, o clique direito permite **Excluir componentes selecionados**, **Manter apenas o painel selecionado**, **Cortar camadas**, **Combinar painéis em uma placa**. A origem é o canto inferior esquerdo do AABB das pastilhas selecionadas. **Arquivo → OCR de designadores** abre "Correção ao vivo do OCR de designadores": a rotulagem automática vem marcada por padrão e o RapidOCR varre a serigrafia e a fixa nos componentes; desmarcada, só os gráficos são exibidos e, após clicar em um componente, você digita na caixa "Designador". F1/F2 alternam para o anterior/próximo. Os resultados são gravados na barra de coordenadas à direita da janela (Designador / X(mm) / Y(mm) / Rotação / Camada), com a barra de camadas à esquerda; a largura das duas colunas é medida a partir dos cabeçalhos e do conteúdo das células na inicialização, e as barras laterais esquerda e direita se expandem até o texto ficar totalmente visível (as colunas ainda podem ser arrastadas depois). A barra inferior distribui coordenadas relativas / zoom / nome da camada / status conforme a largura da janela, encurta quando longo demais e mostra o texto completo em dica, de modo que nunca se sobreponham. **Limpar camadas** descarrega o Gerber, as coordenadas e a pré-visualização, e a tela volta a ficar em branco (a imagem de base importada não fica para trás). O zoom e o arrasto da tela seguem o Yuhua GerView pcbImagePanel: a roda transforma imediatamente o último quadro vetorial 1:1, o arrasto com o botão direito desloca esse quadro, a interseção da mira é um ponto vermelho; as caixas dos componentes ficam sempre sobrepostas em coordenadas de mundo; o redesenho vetorial com antialiasing acontece quando ocioso. A exportação pergunta primeiro a face (superior T / inferior B) e grava CSV / Excel / PDF do desenho de designadores.

Este programa tem apenas a janela de desktop, sem modo de lote por linha de comando para o usuário. `python -m gerber_ocr` simplesmente abre a janela.

## Convenções de nome de camada

| Papel | Indícios de reconhecimento |
|------|----------|
| Serigrafia | `SY`, `silk`, `gto`, `to`, `.gts` traços de máscara de solda (quando não há overlay) |
| Coordenadas de pasta de solda | `SolderPaste`, `钢网`, `paste`, `gtp` |
| Pastilhas/cobre | `TP`, `.gtl` / `.gbl` |

## Testes

```bash
python -m pytest tests -q
```

Sem os Gerbers de negócio baixados, os casos que dependem de `111/`, `DS2L02196A/`, `灯板.gbx` são **ignorados** (o CI não fica vermelho), e o motivo do skip contém o comando de download. Para rodar os testes completos de placa localmente:

```bash
gh release download refs-media --pattern 'yuhua-smt-install.zip' --dir .
gh release download refs-media --pattern 'business-gerber-data.zip' --dir .
unzip -o business-gerber-data.zip
python -m pytest tests -q
```

## Como gravar uma demonstração

1. Depois de instalar as dependências, inicie a janela de desktop na raiz do repositório:
   ```bash
   python -m gerber_ocr serve --samples .
   ```
   Se os exemplos já estiverem extraídos, `DS2L02196A` é carregado automaticamente (se esse diretório não existir, clique em "Abrir" e escolha um Gerber).
2. Comece a gravar a tela (Windows: Win+G ou OBS; macOS: Cmd+Shift+5; Linux: OBS / `ffmpeg -f x11grab`). Gravar apenas a janela do programa basta.
3. Opere nesta ordem:
   - Mova o mouse sobre a tela preta para mostrar a mira em toda a janela e as coordenadas e o zoom ao vivo no canto superior esquerdo; a roda amplia imediatamente o último quadro vetorial (não um PNG em degraus).
   - Após importar o Gerber, confirme a orientação da placa, marque a camada de pastilhas, selecione pastilhas com retângulo para extrair coordenadas; se precisar, mantenha apenas o painel selecionado.
   - Abra **Arquivo → OCR de designadores**, marque a rotulagem automática, e designadores como C63 e U11 aparecem na barra de coordenadas à direita.
   - Clique em **Arquivo → Exportar**, escolha a face `T`, confirme e escolha uma pasta vazia para gerar CSV / Excel / PDF do desenho de designadores.
   - (Opcional) Clique em **Exibir → Negativo** / **Positivo** para trocar a polaridade e depois em **Arquivo → Abrir arquivo** para carregar outro conjunto de exemplos.
4. Pare a gravação. Cerca de 45–90 segundos bastam para deixar o fluxo claro.

## Recursos de referência / arquivos grandes

Os itens a seguir saíram da árvore do Git e foram movidos para a pré-versão privada [refs-media](https://github.com/DireSabbath/gerber-ocr-export/releases/tag/refs-media) (**não** sobrescreva a tag existente `windows-portable`). O antigo `yuhua-ref` foi incorporado a essa release como `yuhua-smt-install.zip`. Os testes e o CI **não precisam** desses arquivos; a ausência deles não é falha do produto.

| Caminho original | Recurso da release | Descrição |
|--------|----------------|------|
| `SMT生产管理系统/` | `smt-mes.zip` | Instalador de MES de referência (cerca de 41MB de exe + desinstalador). **Somente para comparação em campo, não é um produto.** Não inclua instaladores crackeados/de terceiros no pacote portátil nem em outras releases do produto. |
| Antigo `yuhua-ref` | `yuhua-smt-install.zip` | Instalador do Yuhua SMT fast programming system / GerView (referência de layout e do pipeline Gerber). **Não é um produto, não inclua no pacote portátil.** Contém configuração SQL; não faça commit do ini no Git. |
| Interface extraída do instalador | `yuhua-ui.zip` | Janela do GerView, réguas, ícones da barra de ferramentas, cores da camada de coordenadas. **Não é um produto, não inclua no pacote portátil.** Não contém o ini SQL. Use isto para acertar o estilo; não é preciso descompactar o instalador inteiro. |
| `demo.mp4` | `demo.mp4` | Vídeo de demonstração (cerca de 12.5MB) |
| `video/` (28 `.mp4`, antes no Git LFS) | `video.zip` | Coleção de vídeos de demonstração de referência (cerca de 550MB) |
| `111/`, `DS2L02196A/`, `灯板.gbx` | `business-gerber-data.zip` | Dados Gerber de negócio (um zip; extraia de volta na raiz do repositório) |

Download (exige permissão de leitura neste repositório privado):

```bash
# 一次拉齐全部资源
gh release download refs-media --dir refs-media

# 或按文件名
gh release download refs-media --pattern 'smt-mes.zip' --dir .
gh release download refs-media --pattern 'yuhua-smt-install.zip' --dir .
gh release download refs-media --pattern 'yuhua-ui.zip' --dir .
gh release download refs-media --pattern 'demo.mp4' --dir .
gh release download refs-media --pattern 'video.zip' --dir .
gh release download refs-media --pattern 'business-gerber-data.zip' --dir .
```

Extrair `smt-mes.zip` gera `SMT生产管理系统/`; extrair `video.zip` gera `video/*.mp4`; extrair `business-gerber-data.zip` gera `111/`, `DS2L02196A/`, `灯板.gbx`. Esses caminhos já estão no `.gitignore`; não os envie de novo. O manifesto e o SHA256 estão em `MANIFEST.txt` da mesma release.

Desta vez **o histórico do Git não foi reescrito**: commits antigos ainda contêm ponteiros e objetos LFS. Clonar o `main` atual já não baixa esses blobs; recuperar a cota do LFS do GitHub exigiria uma limpeza de histórico à parte.

## Pacote portátil para Windows (sem instalar Python)

O programa, o Python de 64 bits, os modelos de OCR e a janela de desenho WinForms são empacotados em uma pasta que pode ser copiada para Windows 10/11 e executada com duplo clique.

Compile e sobrescreva a pré-versão rolante com um único comando na raiz do repositório:

```bash
python pack/publish_rolling.py
```

**Cada merge em `main` publica um novo pacote**; isso roda apenas no ambiente de nuvem, não via GitHub Actions. Um Cloud Agent hospedado no Cursor **não executa `sessionStart`**, então `.cursor/hooks.json` compara **`origin/main`** com o commit do pacote rolante atual em **`stop` e `afterAgentResponse`**; quando main tem mudanças de produto não publicadas, o hook executa ele mesmo `python pack/publish_rolling.py --ref origin/main` nesta máquina (limite de 600 segundos). Branches de funcionalidade não mescladas em main não são empacotadas. Se o mesmo commit de main já foi compilado, é ignorado. Os logs de compilação vão para stderr; o hook escreve apenas JSON em stdout.

Isso gera `dist/GerberOCR-windows/` e `dist/GerberOCR-windows.zip`, enviados para [windows-portable](https://github.com/DireSabbath/gerber-ocr-export/releases/tag/windows-portable) sobrescrevendo o zip de mesmo nome. Apenas compilar, sem publicar:

```bash
python pack/build_windows_portable.py
```

No Windows, extraia e dê duplo clique em `GerberOCR.bat`. Não separe o diretório `runtime`. Não é preciso ter Python, pip ou Tesseract instalados. Basta baixar `GerberOCR-windows.zip` na página. Cada compilação bem-sucedida sobrescreve o mesmo arquivo.
