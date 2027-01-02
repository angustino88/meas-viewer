---
# A skill for the assistant of Meadas: how to find the reason for one kind of problem.
#
# 1. Replace the texts, here and below. Keep the headings and the words before each colon.
# 2. In Meadas, click Knowledge, Skills, Import files. The skill is a draft at first.
# 3. Try it in a recording whose cause you know, then click "Use it for everybody".
#
# Lines that begin with # up here are only for you. Meadas leaves them out.

# Short, with small letters and hyphens
name: name-of-the-problem

# What the problem is, such as "Find out who brakes the car"
title: "What the problem is"

# recording: to find out what went wrong in the vehicle
# code: to debug source code
area: recording

# When to use it, in up to 400 letters. The assistant chooses a skill only by this and the
# title, so write what people notice or ask, not the cause.
description: "The car does this or that, and the question is why."

# Only if it is not for all vehicles and versions, such as ["Model A", "Release 4"]
tags: []

# The steps of the assistant. Write their names in bold below, so that it knows what you mean.
# For all skills: Search the knowledge, Read a solved case, Check a requirement, Find signals,
#   Statistics, Changes of states, What changed, Search events, Test a cause,
#   Search other recordings, What goes with it, Usual values, Frequencies, Check a sensor,
#   Compare the files, Bus health, Trouble codes
# Only for source code: Search the code, Read the code, Check the logic, Where it is set,
#   Origin of the value, Check a rule, Compare the versions
#
# All parts below can have up to 6,000 letters together. 1,000 to 2,000 work better.
---

## What it needs

The signals, messages or files with their names, and what to do when one is missing.

## How to do it

1. **Find signals** for the function and for what it depends on.
2. **Search events** where the problem happens, with your limit.
3. **What changed** at this moment. Say what to look for, and how to go on after each result.

## How to decide

- This signal changes first: this is the cause.
- This value stays above your limit: this rules the cause out.

## What to watch out for

What looks like a fault but is none, and what people often get wrong.
