# Historical AI cost and failure handling

The saved 7 December 2026 run recorded five questions answered by each model. The historical Standard prices were checked on 8 December 2026. [OpenAI API pricing](https://developers.openai.com/api/docs/pricing)

| Model | USD / million input | USD / million output | Five calls | Average per question | 100 questions |
| --- | ---: | ---: | ---: | ---: | ---: |
| GPT-6 Luna | 0.10 | 0.50 | $0.0101945 | $0.00203890 | $0.203890 |
| GPT-4.1 mini | 0.40 | 1.60 | $0.0304392 | $0.00608784 | $0.608784 |

| Question | Luna input / output tokens | 4.1 mini input / output tokens |
| --- | ---: | ---: |
| 1 | 14,206 / 1,605 | 14,207 / 578 |
| 2 | 11,645 / 1,554 | 11,646 / 598 |
| 3 | 13,791 / 1,689 | 13,792 / 772 |
| 4 | 11,590 / 1,500 | 11,591 / 595 |
| 5 | 11,893 / 1,416 | 11,894 / 699 |

Cost equals input tokens times the input rate plus output tokens times the output rate, divided by one million. The combined estimate was $0.0406337. The planning volume assumes five questions per working day over 20 days. The current version has no verified live token or cost measurement.

The comparison and raw supplier remarks remain available during delays and provider failures. The explanation falls back to local data when the provider is unavailable or the answer fails validation. The dashboard is intended for one procurement user per desktop instance. Concurrent throughput has not been measured.
