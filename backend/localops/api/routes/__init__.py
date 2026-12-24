from localops.api.routes import clients, evidence, figures, operations, session, work_items

ROUTERS = [session.router, clients.router, evidence.router, work_items.router, figures.router, operations.router]
