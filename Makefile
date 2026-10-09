PROJECT_NAME=mirror-clients
IMAGE ?= $(PROJECT_NAME):develop
IMAGE_TEST ?= $(PROJECT_NAME):develop-test
CI_COMMIT_SHORT_SHA ?= $(shell git rev-parse --short HEAD)
GIT_STAMP ?= $(shell git describe || echo v0.1.0)
TWINE_USERNAME ?= unknown
TWINE_PASSWORD ?= unknown
CI_PIPELINE_ID ?= 1
COMPOSE_PROJECT_NAME ?= $(PROJECT_NAME)-$(CI_PIPELINE_ID)
PROJECT_ID ?= $(COMPOSE_PROJECT_NAME)-$(CI_COMMIT_SHORT_SHA)
PROJECT_ID_UNIT=$(PROJECT_ID)-unit
PROJECT_ID_INTEGRATION ?= $(PROJECT_ID)-integration
PUBLISH_STAGE_CONTAINER_NAME ?= $(PROJECT_ID)-publish

# colors
GREEN = $(shell tput -Txterm setaf 2)
YELLOW = $(shell tput -Txterm setaf 3)
WHITE = $(shell tput -Txterm setaf 7)
RESET = $(shell tput -Txterm sgr0)
GRAY = $(shell tput -Txterm setaf 6)
TARGET_MAX_CHAR_NUM = 20

all: help
start: run
clean: remove-compose

.EXPORT_ALL_VARIABLES:

ifdef CI
  TESTS_DEBUG_OPTS =
  REBUILD_IMAGES_FOR_TESTS =
else
  TESTS_DEBUG_OPTS = -s --pdb-errors
  REBUILD_IMAGES_FOR_TESTS = docker-build
endif

## Runs application development on docker. Builds, creates, starts containers for a service. | Common
run: docker-build
	@docker-compose up $(PROJECT_NAME)-local $(PROJECT_NAME)-local

## Stops application. Stops running container without removing them.
stop:
	@docker-compose stop

## Show logs
logs:
	@docker-compose logs -f $(PROJECT_NAME)-local

## Stop application and remove containers for a service.
remove-compose:
	docker ps -a -q -f name=$(COMPOSE_PROJECT_NAME).* | xargs --no-run-if-empty docker stop || exit 0
	docker ps -a -q -f name=$(COMPOSE_PROJECT_NAME).* | xargs --no-run-if-empty docker rm -v -f || exit 0
	docker network ls -q -f name=$(COMPOSE_PROJECT_NAME).* | xargs --no-run-if-empty docker network rm || exit 0

## Runs command `bash` commands in docker container.
bash:
	@docker exec -it $(PROJECT_NAME) bash

## Builds docker image
docker-build:
	@docker build --build-arg version=$(GIT_STAMP) \
		--build-arg twine_username=$(TWINE_USERNAME) \
		--build-arg twine_password=$(TWINE_PASSWORD) \
		-t $(IMAGE) .
	@docker build --target=test --build-arg version=$(GIT_STAMP) \
		--build-arg twine_username=$(TWINE_USERNAME) \
		--build-arg twine_password=$(TWINE_PASSWORD) \
		-t $(IMAGE_TEST) .


## Runs integration tests | Tests
test-integration: $(REBUILD_IMAGES_FOR_TESTS)
	@docker rm -f $(PROJECT_ID_INTEGRATION) || true
	@docker-compose -p $(PROJECT_ID_INTEGRATION) run --name $(PROJECT_ID_INTEGRATION) $(PROJECT_NAME)-test-integration \
		pytest -v -q --cov-report= --cov=mirror_clients test/integration/
	@docker cp $(PROJECT_ID_INTEGRATION):/$(PROJECT_NAME)/.coverage .coverage.integration

## Runs unit tests
test-unit: $(REBUILD_IMAGES_FOR_TESTS)
	@docker rm -f $(PROJECT_ID_UNIT) || true
	@docker-compose -p $(PROJECT_ID_UNIT) run --name $(PROJECT_ID_UNIT) $(PROJECT_NAME)-test-unit \
	pytest -v -q --cov-report= --cov=mirror_clients test/unit/
	@docker cp $(PROJECT_ID_UNIT):/$(PROJECT_NAME)/.coverage .coverage.unit

## Formats code with `flake8`. | Linters
lint: docker-build
	@docker-compose run --rm $(PROJECT_NAME)-test-unit flake8 /$(PROJECT_NAME)/mirror_clients

## Safety checks your installed dependencies for known security vulnerabilities.
safety: docker-build
	@docker-compose run --rm $(PROJECT_NAME)-test-unit safety check --full-report

## Bandit is a tool designed to find common security issues in Python code.
bandit: docker-build
	@docker-compose run --rm $(PROJECT_NAME)-test-unit bandit -r /$(PROJECT_NAME)/mirror_clients

## Publish coverage report | Release
publish-coverage:
	@docker rm -f $(PUBLISH_STAGE_CONTAINER_NAME) || true
	@docker run -d --name $(PUBLISH_STAGE_CONTAINER_NAME) $(IMAGE_TEST) sleep infinity
	@docker cp .coverage.unit $(PUBLISH_STAGE_CONTAINER_NAME):/tmp/
	@docker cp .coverage.integration $(PUBLISH_STAGE_CONTAINER_NAME):/tmp/
	@docker exec $(PUBLISH_STAGE_CONTAINER_NAME) bash -c "cd /tmp && coverage combine && coverage report && coverage html -d cover-html"
	@docker cp $(PUBLISH_STAGE_CONTAINER_NAME):/tmp/cover-html cover-html
	@docker rm -f $(PUBLISH_STAGE_CONTAINER_NAME)

## Create tag
version:
	$(eval GIT_TAG ?= $(shell git describe --abbrev=0))
	$(eval VERSION ?= $(shell read -p "Version: " VERSION; echo $$VERSION))
	echo "Tagged release $(VERSION)\n" > Changelog-$(VERSION).txt
	git log --oneline --no-decorate --no-merges $(GIT_TAG)..HEAD >> Changelog-$(VERSION).txt
	git tag -a -e -F Changelog-$(VERSION).txt $(VERSION)

## Shows help. | Help
help:
	@echo ''
	@echo 'Usage:'
	@echo ''
	@echo '  ${YELLOW}make${RESET} ${GREEN}<target>${RESET}'
	@echo ''
	@echo 'Targets:'
	@awk '/^[a-zA-Z\-_]+:/ { \
		helpMessage = match(lastLine, /^## (.*)/); \
		if (helpMessage) { \
		    if (index(lastLine, "|") != 0) { \
				stage = substr(lastLine, index(lastLine, "|") + 1); \
				printf "\n ${GRAY}%s: \n\n", stage;  \
			} \
			helpCommand = substr($$1, 0, index($$1, ":")-1); \
			helpMessage = substr(lastLine, RSTART + 3, RLENGTH); \
			if (index(lastLine, "|") != 0) { \
				helpMessage = substr(helpMessage, 0, index(helpMessage, "|")-1); \
			} \
			printf "  ${YELLOW}%-$(TARGET_MAX_CHAR_NUM)s${RESET} ${GREEN}%s${RESET}\n", helpCommand, helpMessage; \
		} \
	} \
	{ lastLine = $$0 }' $(MAKEFILE_LIST)
	@echo ''

## Build python package
build-wheel:
	@python3 setup.py $(EGG_INFO) sdist bdist_wheel

## Publish python package
publish-wheel:
	twine upload --skip-existing dist/*