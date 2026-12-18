"""Convert Alloma's Llama-compatible tokenizer and weights using llama.cpp."""
import argparse
import json
from pathlib import Path
import runpy
import sys


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--llama", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    expected = {"type": "Sequence", "pretokenizers": [
        {"type": "Split", "pattern": {"Regex": r"(?i:'s|'t|'re|'ve|'m|'ll|'d)|[^\r\n\p{L}\p{N}]?\p{L}+|\p{N}{1,3}| ?[^\s\p{L}\p{N}]+[\r\n]*|\s*[\r\n]+|\s+(?!\S)|\s+"},
         "behavior": "Isolated", "invert": False},
        {"type": "ByteLevel", "add_prefix_space": False, "trim_offsets": True, "use_regex": False}]}
    tokenizer = json.loads((args.source / "tokenizer.json").read_text(encoding="utf-8"))
    if tokenizer.get("pre_tokenizer") != expected:
        raise ValueError("Alloma tokenizer differs from the verified Llama 3 byte-level split pattern")
    sys.path.insert(0, str(args.llama.resolve()))
    sys.path.insert(0, str(args.llama.resolve() / "gguf-py"))
    from conversion import TextModel
    # Alloma changes the vocabulary while retaining Llama 3's split rules.
    # llama.cpp's token-ID hash table cannot identify that new vocabulary.
    def alloma_pre_tokenizer(self, tokenizer_instance):
        state = json.loads(tokenizer_instance.backend_tokenizer.pre_tokenizer.__getstate__())
        if state != expected:
            raise ValueError("Loaded tokenizer pre-tokenizer mismatch")
        return "llama-bpe"
    TextModel.get_vocab_base_pre = alloma_pre_tokenizer
    sys.argv = ["convert_hf_to_gguf.py", str(args.source.resolve()), "--outtype", "f16", "--outfile", str(args.output.resolve())]
    runpy.run_path(str(args.llama / "convert_hf_to_gguf.py"), run_name="__main__")


if __name__ == "__main__":
    main()
