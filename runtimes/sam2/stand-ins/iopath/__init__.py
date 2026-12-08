"""A stand-in for iopath, which SAM 2's Hiera backbone imports at the top (sam2/modeling/backbones/
hieradet.py) but uses only to read a pretrained trunk when a config names one (`weights_path`), for
training. No SAM 2.1 config at the runtime's pin names one, and the node loads its checkpoint whole,
so nothing here is ever called; anything that is raises, so such a read fails loudly instead of
going on without its weights. iopath is on PyPI as a source distribution only (spec 025).
"""
