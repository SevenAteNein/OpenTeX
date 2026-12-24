//! Connections for co-working on tablets: the desktop app's gui/net.py for a page. A page can open no sockets, so iroh
//! reaches the others through its relays (WebSockets). What they pass on is encrypted from end to end all the same.

use std::cell::RefCell;

use data_encoding::BASE64URL_NOPAD;
use iroh::{
    Endpoint, EndpointAddr, EndpointId, RelayMode, RelayUrl,
    address_lookup::PkarrResolver,
    endpoint::{Connection, RecvStream, SendStream, presets},
};
use wasm_bindgen::prelude::*;

const PROTOCOL: &[u8] = b"opentex/co-working/1";
const READ: usize = 64 * 1024;

fn failed(e: impl std::fmt::Display) -> JsError {
    JsError::new(&e.to_string())
}

/// One end: either accepts connections or makes one.
#[wasm_bindgen]
pub struct Node {
    endpoint: Endpoint,
}

#[wasm_bindgen]
impl Node {
    /// Resolves when others can reach us.
    pub async fn listen() -> Result<Node, JsError> {
        let endpoint = Endpoint::builder(presets::Minimal)
            .relay_mode(RelayMode::Default)
            .alpns(vec![PROTOCOL.to_vec()])
            .bind()
            .await
            .map_err(failed)?;
        endpoint.online().await;
        Ok(Node { endpoint })
    }

    pub async fn quiet() -> Result<Node, JsError> {
        let endpoint = Endpoint::builder(presets::Minimal)
            .relay_mode(RelayMode::Default)
            .address_lookup(PkarrResolver::n0_dns()) // for invitations that name no relay
            .bind()
            .await
            .map_err(failed)?;
        Ok(Node { endpoint })
    }

    /// `key@relay`, as invitations have it. The relay is spelt as iroh does, with a dot at the end: it takes the same
    /// one spelt differently for another, and then every second connection stays silent.
    pub fn address(&self) -> String {
        let key = BASE64URL_NOPAD.encode(self.endpoint.id().as_bytes());
        match self.endpoint.addr().relay_urls().next().and_then(|u| u.host_str().map(|h| (h.to_owned(), u.port()))) {
            Some((host, Some(port))) => format!("{key}@{host}:{port}"),
            Some((host, None)) => format!("{key}@{host}"),
            None => key,
        }
    }

    /// The next one who knocks; nothing once this end is closed.
    pub async fn next(&self) -> Option<Knock> {
        self.endpoint.accept().await.map(|incoming| Knock { incoming: RefCell::new(Some(incoming)) })
    }

    pub async fn dial(&self, key: &str, relay: Option<String>) -> Result<Wire, JsError> {
        let bytes: [u8; 32] = BASE64URL_NOPAD.decode(key.as_bytes()).map_err(failed)?.try_into().map_err(|_| JsError::new("not a key"))?;
        let mut to = EndpointAddr::new(EndpointId::from_bytes(&bytes).map_err(failed)?);
        if let Some(relay) = relay {
            to = to.with_relay_url(format!("https://{relay}/").parse::<RelayUrl>().map_err(failed)?);
        }
        let connection = self.endpoint.connect(to, PROTOCOL).await.map_err(failed)?;
        let (mut send, recv) = connection.open_bi().await.map_err(failed)?;
        send.write_all(b"!").await.map_err(failed)?; // a stream only opens on the other side once it carries something
        Ok(Wire::new(connection, send, recv))
    }

    pub async fn close(&self) {
        self.endpoint.close().await;
    }
}

#[wasm_bindgen]
pub struct Knock {
    incoming: RefCell<Option<iroh::endpoint::Incoming>>,
}

#[wasm_bindgen]
impl Knock {
    pub async fn open(&self) -> Result<Wire, JsError> {
        let incoming = self.incoming.borrow_mut().take().ok_or_else(|| JsError::new("open already"))?;
        let connection = incoming.await.map_err(failed)?;
        let (send, mut recv) = connection.accept_bi().await.map_err(failed)?;
        recv.read_exact(&mut [0u8; 1]).await.map_err(failed)?;
        Ok(Wire::new(connection, send, recv))
    }
}

/// Bytes in both directions. One read and one write at a time.
#[wasm_bindgen]
pub struct Wire {
    connection: Connection,
    send: RefCell<Option<SendStream>>,
    recv: RefCell<Option<RecvStream>>,
}

#[wasm_bindgen]
impl Wire {
    fn new(connection: Connection, send: SendStream, recv: RecvStream) -> Wire {
        Wire { connection, send: RefCell::new(Some(send)), recv: RefCell::new(Some(recv)) }
    }

    /// What has arrived; nothing at the end.
    pub async fn read(&self) -> Result<Option<Vec<u8>>, JsError> {
        let mut recv = self.recv.borrow_mut().take().ok_or_else(|| JsError::new("closed, or reading already"))?;
        let mut buffer = vec![0; READ];
        let got = recv.read(&mut buffer).await.map_err(failed)?;
        *self.recv.borrow_mut() = Some(recv);
        Ok(got.map(|n| {
            buffer.truncate(n);
            buffer
        }))
    }

    pub async fn write(&self, data: Vec<u8>) -> Result<(), JsError> {
        let mut send = self.send.borrow_mut().take().ok_or_else(|| JsError::new("closed, or writing already"))?;
        send.write_all(&data).await.map_err(failed)?;
        *self.send.borrow_mut() = Some(send);
        Ok(())
    }

    /// Resolves when everything written has arrived.
    pub async fn finish(&self) {
        let send = self.send.borrow_mut().take();
        if let Some(mut send) = send {
            if send.finish().is_ok() {
                let _ = send.stopped().await;
            }
        }
    }

    pub fn close(&self) {
        self.connection.close(0u32.into(), b"bye");
    }
}
