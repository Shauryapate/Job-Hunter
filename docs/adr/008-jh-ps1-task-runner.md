# ADR-008: PowerShell task runner next to the Makefile

Date: 2026-12-13
Status: Accepted

## Context

The prompt asks for a Makefile with `make up`, `make test`, `make run-pipeline`, `make backup`. This Windows machine has no `make`.

## Decision

Keep the Makefile for Linux and Docker users. Add `jh.ps1` with the same task names for Windows. Both call the same underlying commands. `jh.ps1 dev` also starts the app from the venv without Docker.

## Consequences

The owner has one-word commands on Windows. Two small files must be kept in step; a test checks both list the same task names.
