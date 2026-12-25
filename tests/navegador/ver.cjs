const { chromium } = require(process.argv[2]); const senha = process.argv[3], S = process.argv[4];
(async () => {
  const b = await chromium.launch({ executablePath: process.argv[5] }), erros = [], T = { timeout: 9000 };
  const abrir = async (o) => { const p = await (await b.newContext(o)).newPage(); p.setDefaultTimeout(9000); p.on('console', (m) => m.type() === 'error' && erros.push(m.text())); p.on('pageerror', (e) => erros.push('PAGE ' + e.message)); p.on('dialog', () => erros.push('ALERTA ABRIU'));
    await p.goto('http://127.0.0.1:3156/'); await p.fill('#s', senha); await p.click('#b'); await p.waitForSelector('#tela h2'); return p; };
  const ok = async (p, n) => { const t = await p.innerText('body'); if (/\[object|undefined|NaN/.test(t)) erros.push('TEXTO RUIM em ' + n); };
  const foto = (p, n, full) => p.screenshot({ path: `${S}/telas/${n}.png`, fullPage: !!full });
  const D = { viewport: { width: 1280, height: 900 } }, nav = (p, t) => p.click(`nav >> text=${t}`);
  const fluxos = {
    trabalho: async () => { const p = await abrir(D); await ok(p, 'hoje'); await foto(p, 'hoje', true); await nav(p, 'Trabalhos'); await p.fill('main textarea', 'Lista de compras <img src=x onerror=alert(1)>'); await p.click('text=Mandar para a fila'); await p.waitForSelector('.lista .e-rodando');
      await p.click('.lista .titulo >> nth=0'); await p.waitForSelector('.pergunta .e-feito'); await p.fill('.pergunta textarea', 'acrescente ovos'); await p.waitForTimeout(4300); if (await p.inputValue('.pergunta textarea') !== 'acrescente ovos') throw Error('perdeu o texto digitado'); await ok(p, 'trabalhos'); await p.click('.pergunta >> text=/^Continuar$/'); await p.waitForSelector('.pergunta >> text=/continua o #/'); },
    conversa: async () => { const p = await abrir(D); await nav(p, 'Conversa'); await p.fill('.papo textarea', 'rode: touch compras.txt'); await p.keyboard.press('Enter'); const c = p.locator('.pergunta', { hasText: 'touch compras' }); await c.waitFor(); await ok(p, 'conversa'); await foto(p, 'conversa'); await c.getByText('Sim, pode').click(); await p.waitForSelector('text=Você aprovou: touch'); await p.waitForSelector('text=Resultado:'); },
    resto: async () => { const p = await abrir(D); await nav(p, 'Rotinas'); await p.click('summary'); await p.fill('main input[maxlength]', 'Pagar a luz'); await p.fill('main textarea', 'Pagar a conta de luz'); await foto(p, 'rotinas', true); await p.click('main button.acao'); await p.waitForSelector('.lista >> text=Pagar a conta de luz'); await ok(p, 'rotinas');
      await nav(p, 'Memória'); await p.click('.lista >> text=Corrigir >> nth=0'); await p.fill('.lista textarea', 'Corrigido aqui'); await p.click('text=/^Salvar$/'); await p.waitForSelector('.lista >> text=Corrigido aqui'); await ok(p, 'memoria');
      await nav(p, 'Ajustes'); await p.waitForSelector('text=Salvar motores'); await ok(p, 'ajustes'); await foto(p, 'ajustes', true); await nav(p, 'Registro'); await p.waitForSelector('table'); await ok(p, 'registro'); await foto(p, 'registro'); await p.click('#tema'); await nav(p, 'Hoje'); await p.waitForSelector('#tela h2'); await foto(p, 'claro'); },
    celular: async () => { const m = await abrir({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 }); for (const t of ['Hoje', 'Conversa', 'Trabalhos', 'Rotinas', 'Memória', 'Ajustes', 'Registro']) { await nav(m, t); await m.waitForTimeout(350); const l = await m.evaluate(() => document.documentElement.scrollWidth - innerWidth); if (l > 0) erros.push(`SOBRA no celular ${t} ${l}px`); if (['Hoje', 'Conversa'].includes(t)) await foto(m, 'cel-' + t); } },
  };
  const parar = async () => { const p = await abrir(D); await p.click('text=Parar tudo'); await p.click('text=Parar e cancelar o que roda?'); await p.waitForSelector('.parado'); await ok(p, 'parado'); await p.click('text=Retomar'); await p.waitForSelector('.parado', { state: 'detached' }); };
  const roda = async ([n, f]) => { try { await f(); console.log('ok   ', n); } catch (e) { console.log('FALHA', n, e.message.slice(0, 300)); } };
  await Promise.all(Object.entries(fluxos).map(roda)); await roda(['parar', parar]);
  console.log('defeitos vistos:', JSON.stringify(erros)); await b.close();
})();
