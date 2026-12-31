from __future__ import annotations

from ahsr.config import Settings


def build_dense(s: Settings):
    if s.encoder_backend == "hash":
        from ahsr.models.hashing import HashDenseEncoder
        return HashDenseEncoder()
    from ahsr.models.dense import HFDenseEncoder
    return HFDenseEncoder(s.dense_model, s.dense_pooling, s.dense_query_prefix, max_length=s.dense_max_tokens,
                          batch_size=s.encode_batch_size, threads=s.torch_threads, cache_dir=s.model_cache_dir)


def build_sparse(s: Settings):
    if s.encoder_backend == "hash":
        from ahsr.models.hashing import HashSparseEncoder
        return HashSparseEncoder()
    from ahsr.models.sparse import HFSparseEncoder
    return HFSparseEncoder(s.sparse_model, s.sparse_max_terms, max_length=s.sparse_max_tokens,
                           batch_size=s.encode_batch_size, threads=s.torch_threads, cache_dir=s.model_cache_dir)
