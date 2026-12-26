package main

import (
	"bytes"
	"context"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"net/netip"
	"net/url"
	"testing"

	"tailscale.com/ipn"
)

// Quien entra desde internet no puede hacerse pasar por la PC ni elegir su IP.
func TestCabecerasFalsas(t *testing.T) {
	var visto http.Header
	puente := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		visto = r.Header.Clone()
		io.Copy(w, r.Body)
	}))
	defer puente.Close()
	destino, _ := url.Parse(puente.URL)
	srv := servidor(destino)
	r := httptest.NewRequest("POST", "https://kizuna.ejemplo.ts.net/api/estado?x=1", bytes.NewBufferString("hola"))
	r = r.WithContext(context.WithValue(r.Context(), claveOrigen{}, "203.0.113.9"))
	r.Header.Set("X-Forwarded-For", "127.0.0.1")
	r.Header.Set("Forwarded", "for=127.0.0.1")
	r.Header.Set("Tailscale-User-Login", "otro@ejemplo")
	r.Header.Set("X-Studio-Key", "123456")
	w := httptest.NewRecorder()
	srv.Handler.ServeHTTP(w, r)
	if w.Code != 200 || w.Body.String() != "hola" {
		t.Fatalf("no pasó el pedido: %d %q", w.Code, w.Body.String())
	}
	if got := visto.Values("X-Forwarded-For"); len(got) != 1 || got[0] != "203.0.113.9" {
		t.Fatalf("X-Forwarded-For = %v", got)
	}
	if visto.Get("Forwarded") != "" || visto.Get("Tailscale-User-Login") != "" || visto.Get("Tailscale-Funnel-Request") == "" {
		t.Fatalf("cabeceras: %v", visto)
	}
	if visto.Get("X-Studio-Key") != "123456" {
		t.Fatal("se perdió el código")
	}
}

func TestOrigen(t *testing.T) {
	a, b := net.Pipe()
	defer a.Close()
	defer b.Close()
	f := &ipn.FunnelConn{Conn: a, Src: netip.MustParseAddrPort("[::ffff:203.0.113.9]:5555")}
	if got := origen(f); got != "203.0.113.9" {
		t.Fatal(got)
	}
}

func TestPuenteApagado(t *testing.T) {
	destino, _ := url.Parse("http://127.0.0.1:1")
	w := httptest.NewRecorder()
	servidor(destino).Handler.ServeHTTP(w, httptest.NewRequest("GET", "https://x/", nil))
	if w.Code != 502 {
		t.Fatal(w.Code)
	}
}

func TestSoloCambios(t *testing.T) {
	var b bytes.Buffer
	s := &salida{w: &b}
	s.avisar(Aviso{Estado: "conectando"})
	s.avisar(Aviso{Estado: "conectando"})
	s.avisar(Aviso{Estado: "activo", URL: "https://x"})
	if n := bytes.Count(b.Bytes(), []byte("\n")); n != 2 {
		t.Fatal(b.String())
	}
}

// El celular recibe la dirección recién cuando responde desde internet.
func TestVisible(t *testing.T) {
	respuesta := `{"Status":3}`
	dns := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Query().Get("name") != "kizuna.ejemplo.ts.net" {
			t.Error(r.URL)
		}
		io.WriteString(w, respuesta)
	}))
	defer dns.Close()
	if ips := direcciones(context.Background(), dns.URL, "kizuna.ejemplo.ts.net"); len(ips) != 0 {
		t.Fatal(ips)
	}
	respuesta = `{"Answer":[{"type":5,"data":"otro."},{"type":1,"data":"203.0.113.9"}]}`
	if ips := direcciones(context.Background(), dns.URL, "kizuna.ejemplo.ts.net"); len(ips) != 1 || ips[0] != "203.0.113.9" {
		t.Fatal(ips)
	}
	codigo := 200
	web := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(codigo) }))
	defer web.Close()
	destino := web.Listener.Addr().String()
	if !responde(context.Background(), "http://kizuna.ejemplo.ts.net/", destino) {
		t.Fatal("respondió 200")
	}
	codigo = 502 // publicado, pero el puente no atiende
	if responde(context.Background(), "http://kizuna.ejemplo.ts.net/", destino) {
		t.Fatal("502 no cuenta")
	}
}
