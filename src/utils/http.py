"""Session HTTP avec reprises automatiques (retries).

On utilise le mécanisme Retry d'urllib3, intégré à requests :
- reprise sur les erreurs de connexion et les codes 429 (trop de requêtes)
  et 500/502/503/504 (serveur indisponible) ;
- attente exponentielle entre deux essais (backoff) ;
- respect de l'en-tête Retry-After envoyé par le serveur.
"""
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


def creer_session(max_retries: int = 5, backoff_factor: float = 2) -> requests.Session:
    retry = Retry(
        total=max_retries,
        connect=max_retries,
        read=max_retries,
        status=max_retries,
        backoff_factor=backoff_factor,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET", "POST"),
        respect_retry_after_header=True,
        raise_on_status=False,   # on laisse raise_for_status() lever l'erreur finale
    )
    session = requests.Session()
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    session.headers.update({"User-Agent": "projet-M2-DE-dvf-pipeline/1.0"})
    return session
