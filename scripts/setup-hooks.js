#!/usr/bin/env node
// setup-hooks.js — Activa los hooks de Git Flow en este clon.
// Se ejecuta automaticamente en 'npm install' via "prepare" en package.json.
// Tambien se puede correr manualmente: node scripts/setup-hooks.js

const { execSync } = require('child_process');
const path = require('path');

const root = path.resolve(__dirname, '..');

try {
    execSync('git config core.hooksPath .githooks', {
        cwd: root,
        stdio: 'ignore',
    });
    console.log('  [OK] Hooks Git Flow activados (.githooks/)');
} catch (_) {
    // git no disponible o no es un repo — silencioso
}
