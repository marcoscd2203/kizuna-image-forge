// Conector del puente móvil de Kizuna Image Forge: publica el puente en internet con HTTPS mediante Tailscale Funnel,
// sin el programa de Tailscale instalado. Es un equipo más de la cuenta de Tailscale del usuario.
//
// Lo abre puente/conector.py. Cuenta cómo va con una línea JSON por la salida y vive lo que vive quien lo abrió: al
// cerrarse la entrada estándar, termina.
package main

import (
	"context"
	"crypto/tls"
	"encoding/json"
	"flag"
	"io"
	"log"
	"net"
	"net/http"
	"net/http/httputil"
	"net/url"
	"os"
	"strings"
	"sync"
	"time"

	"tailscale.com/envknob"
	"tailscale.com/ipn"
	"tailscale.com/tsnet"
)

// Aviso es una línea de la salida. Estado: conectando, entrar (falta iniciar sesión en Enlace), permiso (falta
// habilitar Funnel en Enlace), certificado, propagando (publicado, pero el
// nombre todavía no se ve en internet), activo (publicado en URL; en Enlace se quita el vencimiento) o error.
type Aviso struct {
	Estado string `json:"estado"`
	URL    string `json:"url,omitempty"`
	Enlace string `json:"enlace,omitempty"`
	Texto  string `json:"texto,omitempty"`
	Vence  string `json:"vence,omitempty"` // cuándo vence la clave de este equipo; vacío: no vence
}

type salida struct {
	mu     sync.Mutex
	w      io.Writer
	ultimo Aviso
}

// avisar escribe solo los cambios.
func (s *salida) avisar(a Aviso) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if a == s.ultimo {
		return
	}
	s.ultimo = a
	json.NewEncoder(s.w).Encode(a)
}

type claveOrigen struct{}

// origen devuelve la IP real de quien se conecta desde internet: la conexión llega por un servidor de Tailscale.
func origen(c net.Conn) string {
	if t, ok := c.(*tls.Conn); ok {
		c = t.NetConn()
	}
	if f, ok := c.(*ipn.FunnelConn); ok {
		return f.Src.Addr().Unmap().String()
	}
	if host, _, err := net.SplitHostPort(c.RemoteAddr().String()); err == nil {
		return host
	}
	return "remota"
}

// servidor reenvía cada pedido al puente. El puente reconoce por las cabeceras que viene de internet: lo que mande el
// cliente con esos nombres se descarta, así nadie se hace pasar por la propia PC ni esquiva el límite de intentos.
func servidor(destino *url.URL) *http.Server {
	proxy := &httputil.ReverseProxy{
		FlushInterval: -1,
		ErrorLog:      log.New(io.Discard, "", 0),
		Rewrite: func(p *httputil.ProxyRequest) {
			for nombre := range p.Out.Header {
				if strings.HasPrefix(nombre, "Tailscale-") || strings.HasPrefix(nombre, "X-Forwarded-") || nombre == "Forwarded" {
					p.Out.Header.Del(nombre)
				}
			}
			p.SetURL(destino)
			ip, _ := p.In.Context().Value(claveOrigen{}).(string)
			if ip == "" {
				ip = "remota"
			}
			p.Out.Header.Set("X-Forwarded-For", ip)
			p.Out.Header.Set("X-Forwarded-Proto", "https")
			p.Out.Header.Set("Tailscale-Funnel-Request", "?1")
		},
		ErrorHandler: func(w http.ResponseWriter, _ *http.Request, _ error) { w.WriteHeader(http.StatusBadGateway) },
	}
	return &http.Server{
		Handler:           proxy,
		ReadHeaderTimeout: 15 * time.Second,
		IdleTimeout:       2 * time.Minute,
		ErrorLog:          log.New(io.Discard, "", 0),
		ConnContext: func(ctx context.Context, c net.Conn) context.Context {
			return context.WithValue(ctx, claveOrigen{}, origen(c))
		},
	}
}

func main() {
	carpeta := flag.String("carpeta", "", "dónde se guarda la sesión")
	destino := flag.String("destino", "http://127.0.0.1:8870", "dirección del puente")
	nombre := flag.String("nombre", "kizuna", "nombre del equipo en Tailscale")
	flag.Parse()
	log.SetOutput(io.Discard)
	s := &salida{w: os.Stdout}
	u, err := url.Parse(*destino)
	if err != nil || *carpeta == "" {
		s.avisar(Aviso{Estado: "error", Texto: "Faltan la carpeta o el destino."})
		os.Exit(2)
	}
	if err := os.MkdirAll(*carpeta, 0o700); err != nil {
		s.avisar(Aviso{Estado: "error", Texto: err.Error()})
		os.Exit(1)
	}
	envknob.SetNoLogsNoSupport() // sin mandar registros de uso a Tailscale
	ctx, cancelar := context.WithCancel(context.Background())
	nodo := &tsnet.Server{Dir: *carpeta, Hostname: *nombre, UserLogf: func(string, ...any) {}}
	go func() {
		if err := correr(ctx, nodo, s, u); err != nil && ctx.Err() == nil {
			s.avisar(Aviso{Estado: "error", Texto: err.Error()})
			os.Exit(1)
		}
	}()
	io.Copy(io.Discard, os.Stdin)
	cancelar()
	go func() { time.Sleep(3 * time.Second); os.Exit(0) }()
	nodo.Close()
}

// resolvedores contestan por HTTPS con su IP: en una PC con Tailscale, el DNS de Windows da la dirección interna del
// equipo y no la pública.
var resolvedores = []string{"https://1.1.1.1/dns-query", "https://8.8.8.8/resolve"}

// visible dice si el puente responde desde internet: resuelve el nombre afuera y entra por la dirección pública.
func visible(ctx context.Context, host string) bool {
	for _, r := range resolvedores {
		for _, ip := range direcciones(ctx, r, host) {
			if responde(ctx, "https://"+host+"/", net.JoinHostPort(ip, "443")) {
				return true
			}
		}
	}
	return false
}

func direcciones(ctx context.Context, resolvedor, host string) (ips []string) {
	ctx, listo := context.WithTimeout(ctx, 8*time.Second)
	defer listo()
	r, err := http.NewRequestWithContext(ctx, "GET", resolvedor+"?type=A&name="+url.QueryEscape(host), nil)
	if err != nil {
		return nil
	}
	r.Header.Set("Accept", "application/dns-json")
	resp, err := http.DefaultClient.Do(r)
	if err != nil {
		return nil
	}
	defer resp.Body.Close()
	var dato struct {
		Answer []struct {
			Type int    `json:"type"`
			Data string `json:"data"`
		}
	}
	json.NewDecoder(io.LimitReader(resp.Body, 1<<16)).Decode(&dato)
	for _, a := range dato.Answer {
		if a.Type == 1 {
			ips = append(ips, a.Data)
		}
	}
	return ips
}

func responde(ctx context.Context, direccion, destino string) bool {
	ctx, listo := context.WithTimeout(ctx, 20*time.Second)
	defer listo()
	cliente := &http.Client{Transport: &http.Transport{DisableKeepAlives: true,
		DialContext: func(ctx context.Context, red, _ string) (net.Conn, error) {
			return (&net.Dialer{}).DialContext(ctx, red, destino)
		}}}
	r, err := http.NewRequestWithContext(ctx, "GET", direccion, nil)
	if err != nil {
		return false
	}
	resp, err := cliente.Do(r)
	if err != nil {
		return false
	}
	resp.Body.Close()
	return resp.StatusCode < 500
}

func correr(ctx context.Context, nodo *tsnet.Server, s *salida, destino *url.URL) error {
	s.avisar(Aviso{Estado: "conectando"})
	if err := nodo.Start(); err != nil {
		return err
	}
	lc, err := nodo.LocalClient()
	if err != nil {
		return err
	}
	var publicado string // la dirección, con Funnel ya abierto
	var permiso Aviso    // último pedido de permiso, para no consultarlo en cada vuelta
	var consultado, pedido, abierto time.Time
	visto := false // ya respondió desde internet
	caido := make(chan error, 1)
	for {
		pausa := 2 * time.Second
		st, err := lc.StatusWithoutPeers(ctx)
		switch {
		case err != nil:
			s.avisar(Aviso{Estado: "error", Texto: err.Error()})
		case st.BackendState == "NeedsLogin":
			if st.AuthURL == "" && time.Since(pedido) > 30*time.Second {
				pedido = time.Now()
				lc.StartLoginInteractive(ctx)
			} else if st.AuthURL != "" {
				s.avisar(Aviso{Estado: "entrar", Enlace: st.AuthURL})
			}
		case st.BackendState == "NeedsMachineAuth":
			s.avisar(Aviso{Estado: "permiso", Enlace: "https://login.tailscale.com/admin/machines",
				Texto: "Tu red de Tailscale pide aprobar este equipo."})
		case st.BackendState != "Running" || st.Self == nil:
			s.avisar(Aviso{Estado: "conectando"})
		case publicado == "":
			if ipn.CheckFunnelAccess(443, st.Self) != nil || len(st.CertDomains) == 0 {
				if time.Since(consultado) > 30*time.Second {
					consultado = time.Now()
					permiso = Aviso{Estado: "permiso", Enlace: "https://login.tailscale.com/admin/dns",
						Texto: "Falta habilitar HTTPS y Funnel en tu cuenta de Tailscale."}
					if r, err := lc.QueryFeature(ctx, "funnel"); err == nil && r != nil && r.URL != "" {
						permiso.Enlace = r.URL
					}
				}
				s.avisar(permiso)
				break
			}
			s.avisar(Aviso{Estado: "certificado"})
			plazo, listo := context.WithTimeout(ctx, 2*time.Minute)
			_, _, err := lc.CertPair(plazo, st.CertDomains[0])
			listo()
			if err != nil {
				s.avisar(Aviso{Estado: "error", Texto: "No se pudo obtener el certificado HTTPS: " + err.Error()})
				pausa = 30 * time.Second
				break
			}
			ln, err := nodo.ListenFunnel("tcp", ":443", tsnet.FunnelOnly())
			if err != nil {
				s.avisar(Aviso{Estado: "error", Texto: err.Error()})
				pausa = 15 * time.Second
				break
			}
			publicado, abierto = "https://"+st.CertDomains[0], time.Now()
			go func() { caido <- servidor(destino).Serve(ln) }()
			continue
		// El nombre nuevo tarda unos minutos en verse en internet. Si el celular lo recibe antes, cambia la dirección
		// que le andaba por una que todavía no existe. A la media hora se da por bueno: puede que acá no se pueda probar.
		case !visto && time.Since(abierto) < 30*time.Minute && !visible(ctx, strings.TrimPrefix(publicado, "https://")):
			s.avisar(Aviso{Estado: "propagando"})
			pausa = 10 * time.Second
		default:
			visto = true
			a := Aviso{Estado: "activo", URL: publicado}
			if st.Self.KeyExpiry != nil {
				a.Vence = st.Self.KeyExpiry.UTC().Format(time.RFC3339)
				a.Enlace = "https://login.tailscale.com/admin/machines"
				if len(st.Self.TailscaleIPs) > 0 { // directo a este equipo
					a.Enlace += "/" + st.Self.TailscaleIPs[0].String()
				}
			}
			s.avisar(a)
			pausa = 15 * time.Second
		}
		select {
		case <-ctx.Done():
			return nil
		case err := <-caido:
			return err
		case <-time.After(pausa):
		}
	}
}
