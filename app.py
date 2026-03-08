from flask import Flask, render_template, request, redirect, jsonify, url_for
from core import (
    LANGUAGE_CODES,
    correct_spelling,
    fetch_page,
    fetch_movies_by_url,
    search_movie,
    extract_video_url,
    extract_video_url_from_content,
    get_title_from_movie_page,
)

app = Flask(__name__)


@app.route('/')
def index():
    return render_template('index.html', languages=LANGUAGE_CODES.keys())


@app.route('/language/<language>')
def language_page(language):
    if language == 'all':
        return redirect(url_for('all_page'))

    category = request.args.get('category', 'recent')
    page = request.args.get('page', 1, type=int)
    corrected_language = correct_spelling(language)

    if corrected_language is None:
        return render_template('index.html', error="Invalid language", languages=LANGUAGE_CODES.keys())

    lang_code = LANGUAGE_CODES[corrected_language]

    if category == "recent":
        url = f"https://einthusan.tv/movie/results/?find=Recent&lang={lang_code}&page={page}"
    elif category == "popular":
        url = f"https://einthusan.tv/movie/results/?find=Popularity&lang={lang_code}&ptype=view&tp=alltime&page={page}"
    else:
        url = f"https://einthusan.tv/movie/results/?find=Recent&lang={lang_code}&page={page}"

    movies = fetch_movies_by_url(url)
    next_page = page + 1

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({
            'movies': movies,
            'next_page': next_page,
            'has_more': len(movies) > 0
        })

    return render_template('language.html',
                           language=corrected_language,
                           movies=movies,
                           category=category,
                           current_page=page,
                           next_page=next_page)


@app.route('/search/<language>', methods=['POST'])
def search(language):
    movie_title = request.form.get('movie_title')
    if not movie_title:
        return render_template('language.html', language=language, movies=[], search='', category='')

    results = search_movie(language, movie_title)
    return render_template('language.html', language=language, movies=results, search=movie_title, category='')


@app.route('/watch')
def watch():
    movie_page_url = request.args.get('url')
    movie_title = request.args.get('title', 'Unknown Movie')

    if not movie_page_url:
        return "Movie URL is missing.", 400

    page_content = fetch_page(movie_page_url)
    video_url = extract_video_url_from_content(page_content)

    if video_url:
        return render_template('watch.html', movie_title=movie_title, video_url=video_url)
    else:
        if movie_title == 'Unknown Movie':
            fetched_title = get_title_from_movie_page(movie_page_url, page_content=page_content)
            if fetched_title:
                movie_title = fetched_title

        return render_template('watch.html', movie_title=movie_title, video_url=None, error="Video not found or failed to extract.")


@app.route("/all")
def all_page():
    return render_template("all.html")


if __name__ == '__main__':
    app.run(debug=True)
