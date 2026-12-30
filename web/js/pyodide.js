// Python compilado para o navegador. Mesma linha do Python (3.13) e do OpenCV (4.x) do PC.
export const VERSAO = '0.29.5';
const ENDERECO = `https://cdn.jsdelivr.net/pyodide/v${VERSAO}/full/`;

export async function abrirPython(pacotes) {
  const { loadPyodide } = await import(`${ENDERECO}pyodide.mjs`);
  const py = await loadPyodide({ indexURL: ENDERECO });
  await py.loadPackage(pacotes, { messageCallback: () => {} });
  return py;
}
