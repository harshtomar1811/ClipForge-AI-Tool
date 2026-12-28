"""Makes tiny speech models with random numbers inside.

They have the same files and the same structure as the real ones, but they are a
hundred times smaller. The speech model writes the same sentence for every piece of
sound, and the speaker model guesses. Everything around them is real:
converting, loading, listening, word times and speaker turns. The tests can
therefore run the complete path in seconds and without a download.
"""

import json
from pathlib import Path
from typing import Any

LANGUAGES = ("en", "hi", "ur")
# Start, language, task and "no times": every answer begins after these four.
PROMPT_LENGTH = 4
# What the small model "hears" in every piece of sound.
SENTENCE = "Um, this is basically a small test."


def _byte_letters() -> list[str]:
    """The 256 letters with which Whisper's word list writes all possible bytes."""
    visible = [*range(33, 127), *range(161, 173), *range(174, 256)]
    hidden = [byte for byte in range(256) if byte not in visible]
    return [chr(byte) for byte in visible] + [chr(256 + index) for index in range(len(hidden))]


def make_whisper(folder: Path) -> Path:
    """A model as its maker would publish it, before the conversion."""
    import torch
    from transformers import (
        GenerationConfig,
        WhisperConfig,
        WhisperForConditionalGeneration,
        WhisperTokenizer,
    )

    folder.mkdir(parents=True)
    special = [
        "<|endoftext|>",
        "<|startoftranscript|>",
        *(f"<|{language}|>" for language in LANGUAGES),
        *("<|translate|>", "<|transcribe|>", "<|startoflm|>", "<|startofprev|>"),
        *("<|nospeech|>", "<|notimestamps|>"),
    ]
    # faster-whisper forbids the first part of " -", " '" and " \u2669", so that a model
    # never writes symbols. As pairs, they do not forbid the space itself.
    space = chr(288)
    pairs = [(space, "-"), (space, "'"), (space, "\u00e2")]
    letters = [*_byte_letters(), *("".join(pair) for pair in pairs)]
    # The number of entries and the empty entry mark a model for many languages.
    unused = [f"unused{index}" for index in range(51_865 - 1_502 - len(letters) - len(special))]
    vocabulary = {entry: index for index, entry in enumerate([*letters, *unused, ""])}
    tokenizer = WhisperTokenizer(
        vocab={**vocabulary, "<|endoftext|>": len(vocabulary)},
        merges=pairs,
        additional_special_tokens=special[1:],
    )
    tokenizer.save_pretrained(folder)
    ids = {token: tokenizer.convert_tokens_to_ids(token) for token in special}
    first_time = ids["<|notimestamps|>"] + 1

    torch.manual_seed(1)
    config = WhisperConfig(
        vocab_size=first_time + 1501,
        d_model=32,
        encoder_layers=1,
        decoder_layers=2,
        encoder_attention_heads=2,
        decoder_attention_heads=2,
        encoder_ffn_dim=64,
        decoder_ffn_dim=64,
        num_mel_bins=80,
        bos_token_id=ids["<|endoftext|>"],
        eos_token_id=ids["<|endoftext|>"],
        pad_token_id=ids["<|endoftext|>"],
        decoder_start_token_id=ids["<|startoftranscript|>"],
    )
    model = WhisperForConditionalGeneration(config)
    with torch.no_grad():
        # Each letter gets its own direction, and the place in the sentence decides
        # which letter comes next. The sound has almost no influence.
        embeddings = model.get_input_embeddings().weight
        places = model.model.decoder.embed_positions.weight
        embeddings[:] = 0
        places[:] = 0
        text = [vocabulary[space if letter == " " else letter] for letter in SENTENCE]
        chosen = [*text, ids["<|endoftext|>"]]
        for direction, token in enumerate(dict.fromkeys(chosen)):
            embeddings[token, direction] = 1
        for place, token in enumerate(chosen):
            places[place + PROMPT_LENGTH - 1] = embeddings[token] * 20
        for layer in model.model.decoder.layers:
            for part in (layer.self_attn.out_proj, layer.encoder_attn.out_proj, layer.fc2):
                part.weight *= 0
                part.bias *= 0
        model.model.decoder.layer_norm.weight *= 5
    model.generation_config = GenerationConfig(
        decoder_start_token_id=ids["<|startoftranscript|>"],
        eos_token_id=ids["<|endoftext|>"],
        pad_token_id=ids["<|endoftext|>"],
        suppress_tokens=[],
        begin_suppress_tokens=[],
        lang_to_id={f"<|{language}|>": ids[f"<|{language}|>"] for language in LANGUAGES},
        alignment_heads=[[1, 0], [1, 1]],
        is_multilingual=True,
    )
    model.save_pretrained(folder)
    (folder / "preprocessor_config.json").write_text(
        json.dumps({"feature_size": 80, "sampling_rate": 16000, "hop_length": 160}),
        encoding="utf-8",
    )
    return folder


def make_speakers(folder: Path) -> Path:
    """A model folder with the files of pyannote's speaker separation."""
    import numpy as np
    import torch
    from pyannote.audio.core.task import Problem, Resolution, Specifications
    from pyannote.audio.models.embedding.wespeaker import WeSpeakerResNet34
    from pyannote.audio.models.segmentation import PyanNet

    torch.manual_seed(1)
    segmentation = PyanNet(
        lstm={"hidden_size": 8, "num_layers": 1}, linear={"hidden_size": 8, "num_layers": 1}
    )
    segmentation.specifications = Specifications(
        problem=Problem.MONO_LABEL_CLASSIFICATION,
        resolution=Resolution.FRAME,
        duration=10.0,
        classes=["speaker#1", "speaker#2", "speaker#3"],
        powerset_max_classes=2,
        permutation_invariant=True,
    )
    segmentation.build()
    with torch.no_grad():
        # Always answer "one person is speaking", the second of the possible answers.
        segmentation.classifier.weight *= 0
        segmentation.classifier.bias[:] = 0
        segmentation.classifier.bias[1] = 10
    _save_checkpoint(segmentation, folder / "segmentation")
    embedding = WeSpeakerResNet34()
    embedding.specifications = Specifications(
        problem=Problem.REPRESENTATION, resolution=Resolution.CHUNK, duration=5.0
    )
    _save_checkpoint(embedding, folder / "embedding")

    size, small = 256, 128
    random = np.random.default_rng(1)
    plda = folder / "plda"
    plda.mkdir()
    np.savez(
        plda / "xvec_transform.npz",
        mean1=np.zeros(size),
        mean2=np.zeros(small),
        lda=np.linalg.qr(random.normal(size=(size, small)))[0],
    )
    np.savez(plda / "plda.npz", mu=np.zeros(small), tr=np.eye(small), psi=np.linspace(9, 1, small))
    (folder / "config.yaml").write_text(PIPELINE, encoding="utf-8")
    return folder


PIPELINE = """
dependencies:
  pyannote.audio: 4.0.0
pipeline:
  name: pyannote.audio.pipelines.SpeakerDiarization
  params:
    clustering: VBxClustering
    segmentation: $model/segmentation
    segmentation_batch_size: 32
    embedding: $model/embedding
    embedding_batch_size: 32
    embedding_exclude_overlap: true
    plda: $model/plda
params:
  clustering: {threshold: 0.6, Fa: 0.07, Fb: 0.8}
  segmentation: {min_duration_off: 0.0}
"""


def _save_checkpoint(model: Any, folder: Path) -> None:
    import pytorch_lightning
    import torch

    folder.mkdir(parents=True)
    checkpoint = {
        "state_dict": model.state_dict(),
        "hyper_parameters": dict(model.hparams),
        "pytorch-lightning_version": pytorch_lightning.__version__,
    }
    model.on_save_checkpoint(checkpoint)
    torch.save(checkpoint, folder / "pytorch_model.bin")


def make_topics(folder: Path) -> Path:
    """A tiny model that turns sentences into numbers. It knows single letters."""
    import torch
    from tokenizers import Tokenizer, models, pre_tokenizers, processors
    from transformers import BertConfig, BertModel, PreTrainedTokenizerFast

    letters = "abcdefghijklmnopqrstuvwxyz:."
    names = ["[PAD]", "[UNK]", "[CLS]", "[SEP]", *letters, *(f"##{c}" for c in letters)]
    vocabulary = {name: index for index, name in enumerate(names)}
    tokenizer = Tokenizer(models.WordPiece(vocabulary, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    tokenizer.post_processor = processors.TemplateProcessing(
        single="[CLS] $A [SEP]", special_tokens=[("[CLS]", 2), ("[SEP]", 3)]
    )
    PreTrainedTokenizerFast(
        tokenizer_object=tokenizer,
        **{"pad_token": "[PAD]", "unk_token": "[UNK]", "cls_token": "[CLS]", "sep_token": "[SEP]"},
    ).save_pretrained(folder)
    torch.manual_seed(1)
    BertModel(
        BertConfig(
            vocab_size=len(names),
            **{"hidden_size": 16, "num_hidden_layers": 1, "num_attention_heads": 2},
            **{"intermediate_size": 32, "max_position_embeddings": 512},
        )
    ).save_pretrained(folder)
    return folder
