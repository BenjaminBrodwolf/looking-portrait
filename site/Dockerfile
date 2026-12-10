# Step 1: make one page per language, sitemap.xml and robots.txt (see _build/build.py)
FROM python:3.12-alpine AS build
COPY . /src
RUN python3 /src/_build/build.py /src /out

# Step 2: serve the result
FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /out /usr/share/nginx/html
EXPOSE 80
