# Run the full stack on this machine: gateway, collector, Jaeger and vault.
# deploy/Makefile starts the same stack with Prometheus added.
.PHONY: up down clean logs status test

up:      ## Build and start everything
	docker compose up --build -d

down:    ## Stop everything, keep the data
	docker compose down

clean:   ## Stop everything and delete the vault and collector data
	docker compose down -v

logs:    ## Follow the logs
	docker compose logs -f

status:  ## Show each service and its health
	docker compose ps

test:    ## Test the running stack (pip install pytest httpx)
	AIR_REQUIRE_STACK=1 python3 -m pytest deploy/tests -v
