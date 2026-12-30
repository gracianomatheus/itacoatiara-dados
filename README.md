# itacoatiara-dados

Coleta de dados públicos para o itacoatiara.niteroi.br. Roda no GitHub Actions a cada 15 minutos e grava o resultado em `dados/`. Não tem senha nenhuma no código.

## Como a previsão é feita

Altura da onda = média de dois modelos, cada um corrigido pela boia da Ilha do Pai:

| Modelo | Quem faz | O que entra no site |
|---|---|---|
| WaveWatch III (GFS-Wave) | NOAA, EUA | Altura, período, direção e swell separado |
| IFS, ondas | ECMWF, centro europeu | Altura |
| GFS | NOAA, EUA | Vento, rajada e temperatura |

A correção começa em 1,42 (NOAA) e 1,12 (ECMWF). Depois de 96 horas comparadas com a boia, a coleta passa a calcular a própria correção e grava o acerto em `dados/`.

A confiança de cada dia compara os dois modelos. Até o 3º dia: diferença de até 40 cm é alta, acima disso é média. Do 4º dia em diante: até 20 cm é média, acima disso é baixa.

Se um modelo falhar, a previsão usa só o outro. Se a NOAA falhar, entra o Open-Meteo.

O vento de agora vem, nesta ordem: boia RJ-4, estação do INMET em Niterói (A627), METAR do Santos Dumont (SBRJ) e Open-Meteo.

A primeira rodada demora alguns minutos a mais, porque baixa os modelos inteiros. As seguintes só baixam quando sai rodada nova.

## O gatilho do Open-Meteo

| Situação | O que o site mostra |
|---|---|
| Boia da Ilha do Pai com leitura de até 90 min | A medição dela |
| Boia da Ilha do Pai sem dado | O Open-Meteo é chamado na mesma rodada. Se a boia RJ-4 tiver leitura de até 2 h, o site mostra a RJ-4, porque é medição. Se não, mostra o Open-Meteo, escrito como **estimativa** |
| Open-Meteo também fora | Previsão da NOAA para a hora; depois, a do INPE |
| Nada respondeu | "Sem dado". O site não inventa |
| A boia voltou | Volta para ela na rodada seguinte, sozinho |

"Sem dado" inclui: site fora do ar, chave recusada, leitura velha, sensor travado (repetindo o mesmo número) e valor impossível.

O Open-Meteo também cobre a previsão (se a NOAA falhar), o vento, a temperatura, a chuva das últimas 24 h e o horário da maré (até `manual/mare.csv` ser preenchido).

Cada vez que o gatilho liga ou desliga, a data e o motivo ficam em `dados/estado.json`, em `historico_do_gatilho`.

## Como a água é lida

De hora em hora, a coleta abre o último boletim de Niterói no site do INEA e lê os dois pontos de Itacoatiara: IA001 (Rua das Azaléias) e IA000 (Rua das Papoulas).

- Um ponto impróprio já deixa a praia imprópria no site, e o texto diz qual foi.
- A classificação fica no site até sair a próxima análise, sempre com o dia exato da medição. Só depois de 30 dias sem análise nova o site mostra "sem dado".
- O INEA costuma recusar servidor de fora do Brasil, e o GitHub fica fora. Por isso a rotina da HostGator copia o boletim para `/dados/inea-niteroi.json`, e o GitHub lê essa cópia. **Antes de o site estar no ar, é normal a linha `agua` aparecer como falha.**
- Se o boletim mudar de formato, a coleta recusa a leitura e mantém a última até vencer.

## O que você preenche à mão (pasta `manual/`)

Abra o arquivo no site do GitHub, clique no lápis, mude e salve. A coleta roda na hora.

**agua.json**: normalmente fica vazio, porque a água é lida sozinha (veja abaixo). Serve só para emergência: se você preencher uma análise mais nova que a lida, vale a sua.

```json
{ "resultado": "propria", "coleta": "2026-12-22", "enterococos": 10 }
```

`resultado` é `propria` ou `impropria`. `enterococos` pode ficar `null`.

**avisos.json**: só se a leitura da Marinha falhar. Exemplo:

```json
{ "avisos": [ { "fonte": "Marinha do Brasil", "tipo": "ressaca", "gravidade": 2, "titulo": "Aviso de ressaca", "texto": "Texto oficial", "inicio": "2026-12-28T09:00", "fim": "2026-12-30T21:00", "url": "https://www.marinha.mil.br/chm/" } ] }
```

`tipo`: ressaca, chuva, vento, calor ou outro. `gravidade`: 1 atenção, 2 alerta, 3 alerta máximo. O aviso some sozinho no `fim`.

**mare.csv**: tábua da Marinha, uma linha por maré: `2027-01-01;02:34;1,1`

**config.json**: `veredito_publicado` começa em `false`. Com `true`, o site passa a dizer Itacoaradise e Dia de Onda.

## Fontes

SiMCosta/FURG (boias), NOAA (GFS-Wave, GFS e METAR), ECMWF (dados abertos, CC BY 4.0), INPE/CPTEC, INMET, Defesa Civil (Idap), INEA (boletim de balneabilidade de Niterói), Marinha do Brasil/CHM e Open-Meteo (reserva; gratuito só para uso não comercial).

## Testes

`python -m unittest testes.teste_coleta` (não usa a internet).
