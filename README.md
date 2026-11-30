# Inventra

Sistema de gesti�n de inventario dise�ado para peque�as y medianas tiendas. Controla tu stock, registra compras y ventas, y monitorea tu negocio en tiempo real.

---

## �Qu� puedes hacer con Inventra?

- **Dashboard** - visualiza las estad�sticas de tu negocio y las ventas de los �ltimos 7 d�as
- **Productos** - agrega, edita y elimina productos; busca por nombre o c�digo de barras
- **Proveedores** - registra y gestiona tus proveedores
- **Compras** - registra entradas de mercanc�a y el stock se actualiza autom�ticamente
- **Ventas** - registra ventas y consulta tus ganancias en tiempo real
- **Modo Cajero** - punto de venta r�pido para el d�a a d�a
- **Alertas de stock** - notificaciones autom�ticas cuando un producto est� por agotarse
- **Movimientos de inventario** - historial de existencias iniciales, compras, ventas y ajustes con stock anterior y nuevo

---

## Acceso

Accede a la aplicaci�n en: **https://sistema-gestion-inventario.onrender.com/login?next=%2F**. Por seguridad, este repositorio no publica credenciales. Configura `ADMIN_USERNAME` y `ADMIN_PASSWORD` en el entorno de despliegue; si la cuenta ya existe, la contrase�a configurada se sincroniza al iniciar la aplicaci�n. El registro p�blico est� desactivado por defecto.

---

## Tecnolog�a

| Capa | Tecnolog�a |
|---|---|
| Backend | Flask 3.0 + SQLAlchemy 2.0 |
| Base de datos | PostgreSQL |
| Frontend | Bootstrap 5 + Chart.js |
| Autenticaci�n | Flask-Login |

Variables de entorno necesarias en producci�n: `SECRET_KEY`, `DATABASE_URL` y `ADMIN_PASSWORD`. Si se crea la primera cuenta en local sin `ADMIN_PASSWORD`, el programa genera una contrase�a temporal y la muestra en la consola de arranque. Para permitir el registro p�blico (no recomendado en una tienda de un solo negocio), establece `ENABLE_REGISTRATION=true`. El reinicio destructivo de la base de datos est� apagado por defecto; solo se habilita manualmente con `ENABLE_DB_RESET=true`.

## Sugerencias de proveedores

El formulario de proveedores incluye opciones de fabricantes y marcas de consumo comunes en tiendas colombianas (Bavaria, Postob�n, Coca-Cola FEMSA, Grupo Nutresa, PepsiCo, Alpina, Colanta, Alquer�a, Unilever, Bimbo, Ramo y Colombina), adem�s de distribuidores de la regi�n Caribe como La Junior, Distribuciones Masivas La Luz y Distribuciones Rosimar. Son sugerencias editables: registra �nicamente las empresas que realmente abastecen tu negocio y completa sus datos de contacto con informaci�n verificada.

## Dise�o visual

La interfaz usa una paleta c�lida inspirada en tiendas de barrio: crema, carb�n y terracota, con acentos �mbar y verde azulado para estados y m�tricas.

