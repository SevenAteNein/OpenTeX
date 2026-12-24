// The connections that cowork.js talks through: iroh as WebAssembly (mobile/net), loaded when somebody needs it.

/** iroh writes `relay.example.` with a dot at the end. That is right, but WebKit then finds no certificate for it. */
export const undotted = (url) => String(url).replace(/^(\w+:\/\/[^/:?#]+)\.(?=[/:?#]|$)/, "$1");
function undot() {
  const { WebSocket, fetch } = globalThis;
  globalThis.WebSocket = class extends WebSocket {
    constructor(url, protocols) {
      super(undotted(url), protocols);
    }
  };
  globalThis.fetch = (what, how) => {
    const url = what.url ?? String(what);
    const clean = undotted(url);
    return fetch(clean === url ? what : what.url ? new Request(clean, what) : clean, how);
  };
}

let loading;
const load = () =>
  (loading ??= (async () => {
    const at = new URL("net/opentex_net.js", document.baseURI).href;
    const net = await import(at);
    await net.default();
    undot();
    return net;
  })().catch((e) => {
    loading = null;
    console.error(e);
    throw new Error("The part of the app that connects to others could not be loaded.");
  }));
const within = (promise, ms, why) => {
  let timer;
  return Promise.race([promise, new Promise((_, no) => (timer = setTimeout(() => no(new Error(why)), ms)))]).finally(() => clearTimeout(timer));
};

export async function listen() {
  const net = await load();
  const node = await within(net.Node.listen(), 25000, "No relay answered. Is this tablet connected to the internet?");
  return {
    address: node.address(),
    async each(connected) {
      for (let knock; (knock = await node.next()); ) within(knock.open(), 10000, "no greeting").then(connected, () => {});
    },
    close: () => node.close(),
  };
}

export async function dial({ key, relay }) {
  const net = await load();
  const node = await net.Node.quiet();
  try {
    return { node, wire: await within(node.dial(key, relay), 25000, "too late") };
  } catch (e) {
    console.error(e);
    node.close();
    throw new Error("The host cannot be reached. Is it still sharing, and are both devices online?");
  }
}
