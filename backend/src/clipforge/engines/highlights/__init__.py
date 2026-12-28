"""Finds the parts of a transcript that work as short clips.

topics      where does the video begin a new topic?
candidates  every possible clip, measured and reduced to a short list
judge       the language model rates the short list and writes headlines
honest      is every number and name of a headline really in the clip?
score       one number per clip, and the final choice
"""
