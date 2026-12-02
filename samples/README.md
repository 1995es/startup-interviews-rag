# Samples: 10 Itnig episodes

Full transcripts of 10 videos from the [Itnig](https://www.youtube.com/@itnig) channel,
picked at random (10.2 h of audio · 104,233 words) and produced with this repository's
pipeline:

```bash
poetry run python startup_interviews_rag/interfaces/cli/transcribe.py "<url>" --language es --min-speakers 2
```

The episodes are in Spanish, and so are the transcripts. They are the sample corpus
used to design and test the ingestion pipeline.

## How they were picked

A reproducible draw over the channel's video list (`yt-dlp --flat-playlist`, 683
videos, fetched on 2026-09-10), restricted to the 525 lasting between 10 and 90 minutes
to leave out shorts and loose clips: `random.seed(20260910)` +
`random.sample(candidates, 10)`. The full details are in
[`selection.json`](selection.json).

## The ten episodes

| # | Video | Published | Duration | Turns | Voices | JSON |
|---|---|---|---|---|---|---|
| 1 | [Debate sobre la IA con ingenieros de Factorial \| Tertulia de itnig](https://www.youtube.com/watch?v=i-ZOzESUG4U) | 2026-04-03 | 1 h 30 min | 301 | 10 | [json](01-debate-sobre-la-ia-con-ingenieros-de-factorial-tertulia.json) |
| 2 | [Wallbox, líder en carga de vehículos eléctricos - Podcast 203](https://www.youtube.com/watch?v=O86d0vLhZ8o) | 2021-08-30 | 1 h 19 min | 130 | 4 | [json](02-wallbox-lider-en-carga-de-vehiculos-electricos-podcast.json) |
| 3 | [FACTORIAL compra FUELL: TODOS los DETALLES \| Podcast #300](https://www.youtube.com/watch?v=NBRsqb57UGk) | 2023-10-03 | 1 h 12 min | 232 | 6 | [json](03-factorial-compra-fuell-todos-los-detalles-podcast-300.json) |
| 4 | [Desbancando a la banca con Ritmo - Podcast 202](https://www.youtube.com/watch?v=T1TnElUx_Lc) | 2021-08-09 | 1 h 06 min | 128 | 4 | [json](04-desbancando-a-la-banca-con-ritmo-podcast-202.json) |
| 5 | [Takeaways de Factorial, Veo2 y ¿Vuelve Enron?](https://www.youtube.com/watch?v=rxpnoY6vvqg) | 2024-12-20 | 1 h 06 min | 209 | 3 | [json](05-takeaways-de-factorial-veo2-y-vuelve-enron.json) |
| 6 | [De CEO en Rakuten a ABA English con Marc Vicente - Podcast 99](https://www.youtube.com/watch?v=cskcbNYFUss) | 2019-07-22 | 56 min | 101 | 4 | [json](06-de-ceo-en-rakuten-a-aba-english-con-marc-vicente-podcas.json) |
| 7 | [Salir en el New York Times me generó 200M € al año \| Ferran Adrià \| El PLAYBook by Itnig #3](https://www.youtube.com/watch?v=AO8ty6W2rzE) | 2024-06-24 | 48 min | 159 | 4 | [json](07-salir-en-el-new-york-times-me-genero-200m-al-ano-ferran.json) |
| 8 | [Alquiler de barcos con Octavi Uyà de Nautal - Podcast 121](https://www.youtube.com/watch?v=yOLw6ncCJwY) | 2020-01-07 | 47 min | 169 | 3 | [json](08-alquiler-de-barcos-con-octavi-uya-de-nautal-podcast-121.json) |
| 9 | [ChatGPT y su futuro con Microsoft - Tertulia #41](https://www.youtube.com/watch?v=ByUPHrcSoEA) | 2023-01-13 | 43 min | 138 | 5 | [json](09-chatgpt-y-su-futuro-con-microsoft-tertulia-41.json) |
| 10 | [El fiasco de Bard y la guerra de los chatbots - Tertulia #45](https://www.youtube.com/watch?v=csYm72OZNuM) | 2023-02-10 | 43 min | 175 | 6 | [json](10-el-fiasco-de-bard-y-la-guerra-de-los-chatbots-tertulia.json) |

## What each file holds

- `NN-title.json`: the pipeline output, `[{text, speaker, start, end}]`, one element
  per turn, with turns cut **per word** rather than per segment.

## Caveats

- Everything is **automatic and unreviewed**: Whisper invents words on bad audio, mangles
  proper names and punctuates its own way.
- `SPEAKER_XX` is a label, not a person. Diarization groups voices by acoustic
  similarity; it does not know who is who, and sometimes splits or merges speakers.
- WhisperX's raw JSON (with `words`, `score`…, ~5 MB per video) is not kept: the
  pipeline groups the turns and writes the flat list directly.
- The content of the videos belongs to Itnig; these transcripts are here for analysis
  and search purposes only.
