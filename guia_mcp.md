# Guía: conectar el MCP de Edubot a Claude

Esta guía es para **usar** el MCP de recuperación del Discord (Edubot) desde Claude. El
servidor ya está desplegado; aquí solo conectas tu cliente de Claude (Code, Desktop o Web).
No necesitas instalar nada del servidor ni pegar API keys: la autenticación es por **OAuth**
(inicias sesión en el navegador).

- **URL del MCP:** `https://edubotmcp.uner.gy/mcp`
- **Autenticación:** OAuth (WorkOS AuthKit). Al conectar por primera vez se abre el login en
  el navegador.

---

## Requisitos

- Una cuenta de **Claude**.
  - Para **Claude Desktop** y **Claude Web**, los *conectores personalizados* (custom
    connectors) suelen requerir un plan **de pago** (Pro / Team / Enterprise). En cuenta
    gratuita puede que no veas la opción.
  - **Claude Code** (CLI) admite MCP en cualquier plan.
- Una **cuenta de usuario en el login de Edubot** (WorkOS). Si no tienes una, en la pantalla
  de login puedes registrarte con tu correo (te llega un código de verificación). Si el
  registro está cerrado, pídele a quien administra Edubot que te cree el usuario.

> ⚠️ En **Configuración avanzada** (OAuth Client ID / Secret) **NO** pongas nada: déjalo
> vacío. El servidor usa registro dinámico de clientes (DCR) y Claude se registra solo.

---

## Claude Code (CLI)

1. Agrega el conector (transporte HTTP):

   ```bash
   claude mcp add --transport http edubot https://edubotmcp.uner.gy/mcp
   ```

   > El nombre `edubot` es solo una etiqueta local; puedes usar otra.

2. La **primera vez** que lo uses, Claude Code abre el navegador para el **login OAuth**.
   Inicia sesión y autoriza.

3. Verifica que quedó conectado:

   ```bash
   claude mcp list          # debe mostrar 'edubot' como conectado
   ```
   Dentro de una sesión de Claude Code también puedes usar el comando `/mcp` para ver el
   estado y las herramientas.

**Gestionar el conector:**
```bash
claude mcp get edubot       # ver detalles
claude mcp remove edubot    # quitarlo
```

> Por defecto el conector queda guardado para tu usuario. Si quieres que viva en el proyecto
> (compartido vía repo) o solo en tu máquina, mira las opciones de *scope* con
> `claude mcp add --help` (`--scope local|user|project`).

---

## Claude Desktop

1. Abre **Settings** (Ajustes) → **Connectors** (Conectores).
2. Click en **Add custom connector** (Agregar conector personalizado).
3. Completa:
   - **Nombre:** `Edubot` (el que quieras)
   - **URL:** `https://edubotmcp.uner.gy/mcp`
   - **Configuración avanzada:** déjala **vacía**.
4. Guarda. Se abrirá el **login OAuth** en el navegador → inicia sesión y autoriza.
5. Las herramientas aparecen en el menú de conectores (🔌) dentro del chat.

**Alternativa (si tu versión no tiene "custom connector"):** puedes usar el puente
`mcp-remote`, que gestiona el OAuth por ti:
```bash
npx mcp-remote https://edubotmcp.uner.gy/mcp
```
(y apuntar Claude Desktop a esa configuración local de MCP).

---

## Claude Web (claude.ai)

1. Entra a **https://claude.ai/settings/connectors**
2. Click en **Add custom connector** (Agregar conector personalizado).
3. Completa:
   - **Nombre:** `Edubot`
   - **URL:** `https://edubotmcp.uner.gy/mcp`
   - **Configuración avanzada:** **vacía** (sin Client ID ni Secret).
4. Click en **Conectar** → se abre el **login OAuth** → inicia sesión y autoriza.
5. Vuelve a una conversación: activa el conector y verás las herramientas en el menú 🔌.

---

## Las herramientas disponibles

Una vez conectado, Claude puede usar estas 5 herramientas sobre la información del Discord
(resúmenes y mensajes). Todas aceptan opcionalmente `start_date`/`end_date` en formato
`YYYY-MM-DD` (por defecto, los últimos 4 meses):

| Herramienta | Qué hace |
|---|---|
| `bm25_search` | Búsqueda **léxica** (BM25) sobre los resúmenes; devuelve los resúmenes crudos más relevantes. |
| `bm25_answer` | Igual que la anterior, pero un LLM redacta la **respuesta final** en español. |
| `naive_rag_search` | Búsqueda **semántica** (embeddings) sobre los resúmenes; devuelve los fragmentos crudos. |
| `naive_rag_answer` | Igual, pero un LLM redacta la **respuesta final** en español. |
| `search_by_keyword` | Busca una **palabra clave** en los mensajes crudos (modo `ilike` o `regex`), reúne el contexto por canal y redacta una respuesta parcial. |

**Ejemplos de cómo pedírselo a Claude:**
- *"Usa `bm25_answer` para resumir qué se ha discutido sobre el despliegue en producción este mes."*
- *"Con `search_by_keyword` busca la palabra 'pgvector' (modo ilike) y dime en qué contexto apareció."*

> En Desktop/Web las herramientas pueden estar en modo **"Requiere aprobación"**: Claude te
> pedirá permiso antes de ejecutarlas la primera vez. Puedes cambiarlo a automático en la
> configuración del conector.

---

## Problemas comunes

| Síntoma | Causa / solución |
|---|---|
| No aparece "Add custom connector" en Desktop/Web | Tu plan de Claude no admite conectores personalizados (requiere plan de pago). Usa Claude Code, que sí los admite. |
| Pide un "OAuth Client ID" obligatorio | Dejaste algo en *Configuración avanzada* o el servidor cambió. Deja esos campos **vacíos**. |
| El login OAuth se completa pero el conector no termina de conectar | Reintenta: **elimina** el conector y agrégalo de nuevo (a veces queda un token viejo en caché). |
| Las herramientas dan **401** al usarlas | Problema del lado del servidor/WorkOS (no tuyo). Avisa a quien administra Edubot. |
| No tienes usuario para iniciar sesión | Regístrate en la pantalla de login (si está habilitado) o pide que te creen el usuario en WorkOS. |

---

¿Dudas o algo no conecta? Contacta a quien administra el despliegue de Edubot
(servidor + WorkOS).
