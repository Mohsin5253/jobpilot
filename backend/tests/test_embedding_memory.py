from unittest.mock import Mock

from app.embeddings import Embedder


async def test_embedding_preserves_order_with_single_document_batches():
    embedder = Embedder()
    model = embedder._model = Mock()
    vectors = [Mock() for _ in range(35)]
    for i, vector in enumerate(vectors):
        vector.tolist.return_value = [i]
    model.embed.return_value = iter(vectors)
    texts = [str(i) for i in range(35)]
    assert await embedder.embed(texts) == [[i] for i in range(35)]
    model.embed.assert_called_once_with(texts, batch_size=1)
