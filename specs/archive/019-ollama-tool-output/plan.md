# 019-ollama-tool-output — Plan

`build_chat_agent` の `NativeOutput` 分岐を削除し、`output_type=ChatResponse` にする。
実装済みのプロバイダで分岐に入っていたのは Ollama だけだった(watsonx の 2 経路は偽)。

弱いモデルがツールを呼ばずに文章で答える危険は残る。この分岐はもともと、
`granite4.1:8b` のその失敗を避けるために入れた。実機で確かめる。
