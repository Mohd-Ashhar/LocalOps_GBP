from localops.api.routes import clients, evidence, operations, session, work_items

ROUTERS = [session.router, clients.router, evidence.router, work_items.router, operations.router]
