"""Keep legends and explanatory notes outside every waveform data rectangle."""

from collections import defaultdict

from matplotlib.font_manager import FontProperties
from matplotlib.legend import Legend


def note(ax, text, color="#303030"):
    """Queue a note for the separate information strip below this subplot."""
    if not hasattr(ax, "_waveform_notes"):
        ax._waveform_notes = []
    ax._waveform_notes.append((text, color))


def _wrap(text, renderer, font, width):
    result = []
    for paragraph in text.splitlines():
        line = ""
        for char in paragraph:
            candidate = line+char
            if line and renderer.get_text_width_height_descent(candidate, font, False)[0] > width:
                result.append(line); line = char
            else:
                line = candidate
        result.append(line)
    return result


def arrange(fig):
    """Allocate separate data and information strips, including twin y axes.

    Data arrays, axis limits, spans and event markers are left untouched. The
    original legend handles are retained, including combined twin-axis legends.
    """
    groups = defaultdict(list)
    for ax in fig.axes:
        spec = ax.get_subplotspec()
        key = (spec.rowspan.start, spec.rowspan.stop, spec.colspan.start, spec.colspan.stop)
        groups[key].append(ax)
    grid = next(iter(fig.axes)).get_subplotspec().get_gridspec()
    rows, cols = grid.nrows, grid.ncols
    assert all(b-a == 1 for a, b, _, _ in groups), "Subplots spanning multiple rows are unsupported"
    width, original_height = fig.get_size_inches()
    left = .85
    right = .85 if any(len(axes)>1 for axes in groups.values()) else .22
    gap = .88 if cols>1 else 0.
    column_width = (width-left-right-gap*(cols-1))/cols
    fig.canvas.draw(); renderer = fig.canvas.get_renderer()
    plans = {}
    for key, axes in groups.items():
        span = key[3]-key[2]
        panel_width = span*column_width + (span-1)*gap
        handles, labels, notes = [], [], []
        for ax in axes:
            legend = ax.get_legend()
            if legend is not None:
                handles.extend(legend.legend_handles)
                labels.extend(item.get_text() for item in legend.get_texts())
                legend.remove()
            notes.extend(getattr(ax, "_waveform_notes", []))
            assert not ax.texts, "Use note() for explanations instead of drawing text on waveform data"
        legend_height = 0.
        columns = 1
        if handles:
            for columns in range(min(3, len(handles)), 0, -1):
                trial = Legend(axes[0], handles, labels, ncols=columns, fontsize=8.5,
                               frameon=False, columnspacing=1.25, borderaxespad=0)
                box = trial.get_window_extent(renderer)
                if box.width <= panel_width*fig.dpi-6:
                    legend_height = box.height/fig.dpi
                    break
            else:
                raise ValueError("A legend label is wider than its subplot information strip")
        wrapped = []
        font = FontProperties(size=8.)
        for text, color in notes:
            lines = _wrap(text, renderer, font, panel_width*fig.dpi-6)
            wrapped.append(("\n".join(lines), color, len(lines)*8/72*1.3))
        info_height = legend_height+sum(h for _, _, h in wrapped)
        if handles and wrapped: info_height += .07
        if info_height: info_height += .06
        data_height = max(1.0, axes[0].get_position().height*original_height)
        plans[key] = {"axes": axes, "handles": handles, "labels": labels,
                      "columns": columns, "legend_height": legend_height,
                      "notes": wrapped, "info_height": info_height,
                      "data_height": data_height, "panel_width": panel_width}
    row_data = [max(p["data_height"] for k, p in plans.items() if k[0] == r) for r in range(rows)]
    row_info = [max(p["info_height"] for k, p in plans.items() if k[0] == r) for r in range(rows)]
    title_space, label_space, row_gap, outer = .39, .53, .15, .10
    height = sum(row_data)+sum(row_info)+rows*(title_space+label_space+row_gap)+outer
    fig.set_size_inches(width, height)
    cursor = height-outer
    information, data_axes, panel_reports = [], [], []
    for r in range(rows):
        top = cursor-title_space
        bottom = top-row_data[r]
        info_top = bottom-label_space
        for key, p in plans.items():
            if key[0] != r: continue
            x = left+key[2]*(column_width+gap)
            panel_width = p["panel_width"]
            for ax in p["axes"]:
                ax.set_position((x/width, bottom/height, panel_width/width, row_data[r]/height))
                data_axes.append(ax)
            if p["info_height"]:
                h = p["info_height"]
                info = fig.add_axes((x/width, (info_top-h)/height, panel_width/width, h/height))
                info.axis("off")
                offset = 0.
                if p["handles"]:
                    legend = info.legend(p["handles"], p["labels"], ncols=p["columns"],
                        fontsize=8.5, frameon=False, columnspacing=1.25,
                        loc="upper center", bbox_to_anchor=(.5, 1), borderaxespad=0)
                    information.append(legend)
                    offset = p["legend_height"]+.07
                for text, color, note_height in p["notes"]:
                    artist = info.text(0, 1-offset/h, text, transform=info.transAxes,
                        va="top", ha="left", fontsize=8, color=color, linespacing=1.3)
                    information.append(artist)
                    offset += note_height
            panel_reports.append({"row": r+1, "column": key[2]+1,
                "legend_labels": p["labels"], "notes": [text for text, _, _ in p["notes"]],
                "legend_columns": p["columns"], "information_strip": bool(p["info_height"])})
            if key[3]-key[2] > 1:
                panel_reports[-1]["column_span"] = key[3]-key[2]
        cursor = info_top-row_info[r]-row_gap
    fig.canvas.draw(); renderer = fig.canvas.get_renderer()
    for artist in information:
        box = artist.get_window_extent(renderer)
        assert box.x0 >= 0 and box.x1 <= fig.bbox.width+1 and box.y0 >= 0, "Clipped information strip"
        for ax in data_axes:
            assert not box.overlaps(ax.get_window_extent(renderer)), "Explanation overlaps a waveform"
            for label in (ax.title, ax._left_title, ax.xaxis.label):
                if label.get_visible() and label.get_text():
                    assert not box.overlaps(label.get_window_extent(renderer)), "Explanation overlaps a title or axis label"
    for a, artist in enumerate(information):
        for other in information[a+1:]:
            assert not artist.get_window_extent(renderer).overlaps(other.get_window_extent(renderer)), "Information items overlap"
    return {"passed": True, "legend_and_notes_outside_plot": True,
            "information_items_checked": len(information), "panels": panel_reports,
            "figure_size_inches": [round(width, 3), round(height, 3)]}
