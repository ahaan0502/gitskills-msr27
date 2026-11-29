# E5 Step 3 Colab staging

Use this folder as the local staging reference for the private Colab run.

Recommended private Google Drive layout:

```text
My Drive/gitskills-e5/
  phrasing_input_shards.zip
  E5-r01-primary-colab/
```

The input archive should contain `shard=0` through `shard=15` from the E4
phrasing input shards. The completed embedding Parquet file, completion marker,
worker checkpoints, and pilot summary should be copied into
`E5-r01-primary-colab/`. Keep both folders private. Do not place dataset files,
Parquet files, or SQLite files in the repository.
