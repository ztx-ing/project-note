# 需修改的参数
## registry group 名称
GROUP_ID=kcf_dl_kps
## app id
APP_ID=kcf_dl_kps
## app name
APP_NAME=kcf_dl_kps
## 平台版本
PLATFORM_VERSION=3.1.0
## dap 平台类別，前端就是 frontend, 后端就是 backend
DAP_TYPE=backend
## registry 位置
DOCKER_REGISTRY_URL=registry.digiwincloud.com

SHELL=/bin/bash

# npm 相关指令
NPM=npm
NPM_INSTALL=$(NPM) install
NPM_RUN=$(NPM) run
NPM_TEST=$(NPM) test
NPM_BUILD=$(NPM_RUN) build
NPM_BUILD_PROD=$(NPM_BUILD)-prod

# angular 相关指令
NG=ng
NG_SERVE=$(NG) serve
NG_SERVE_PROD=$(NG_SERVE) prod


#版本控制
VERSION:=$(shell cat VERSION)
SUB_VERSION_FILE=./version_control/BUILD

#docker
DOCKER_CMD=docker
DOCKER_BUILD=$(DOCKER_CMD) build
DOCKER_RM_IMAGE=$(DOCKER_CMD) rmi
DOCKER_PUSH=$(DOCKER_CMD) push
DOCKER_IMAGE_REGISTRY=$(DOCKER_REGISTRY_URL)/$(GROUP_ID)/
DOCKER_IMAGE_NAME=$(APP_ID)$(DAP_TYPE)-$(PLATFORM_VERSION)
DOCKER_FULL_IMAGE=$(DOCKER_IMAGE_REGISTRY)$(DOCKER_IMAGE_NAME):$(VERSION).$(shell cat $(SUB_VERSION_FILE))
#Git
GIT_REPOSITORY=http://10.40.42.38/BP05G0/ops_frontend.git
GIT_CMD=git
GIT_ADD_REMOTE=$(GIT_CMD) remote add origin
GIT_BRANCH=$(GIT_CMD) branch
GIT_ADD=$(GIT_CMD) add
GIT_COMMIT=$(GIT_CMD) commit
GIT_PUSH=$(GIT_CMD) push
GIT_CURRENT_BRANCH=$(GIT_BRANCH) --show-current

init:
	$(GIT_ADD_REMOTE) $(GIT_REPOSITORY)
install:
	$(NPM_INSTALL)
test:
	$(NPM_TEST)
unit-test: install test
build:
	$(NPM_INSTALL)
	$(NPM_BUILD_PROD)
build_prod:
	$(NPM_INSTALL)
	$(NPM_BUILD_PROD)
move_dist:
	tar cvf dist.tar dist
	mv dist.tar buildfile
clean:
	rm -rf buildfile/dist.tar
	rm -rf dist

docker_build:
	@echo "开始打包 Docker Image - $(DOCKER_FULL_IMAGE)"
	$(DOCKER_BUILD) -t $(DOCKER_FULL_IMAGE) .
docker_push:
	@echo "开始 push docker image - $(DOCKER_FULL_IMAGE)"
	$(DOCKER_PUSH) $(DOCKER_FULL_IMAGE)
docker_clean:
	$(DOCKER_RM_IMAGE) $(DOCKER_FULL_IMAGE)
docker_ci: vc docker_build docker_push docker_clean
vc:
	@make -C version_control branch=$$branch
add_tag:
	@make -C version_control commit_record add_tag
to_git:
	@make -C version_control branch=$$branch commit_record
	@make -C version_control branch=$$branch add_tag